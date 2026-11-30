"""Biznes mantiq: xabar yuborish, suhbatlar, hop, bildirishnomalar, hodisalar."""
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

import config
from hub import hub
from models import (Alert, Channel, ChannelMember, Conversation, Event, Member, Message, Notification,
                    Project, Task)
from security import limiter, scan_secret
from stickers import is_light

SLUG_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MENTION_RX = re.compile(r"(?<![\w@/`])@([a-z0-9][a-z0-9_-]{0,63})")
CODE_RX = re.compile(r"```.*?```|`[^`\n]*`", re.S)


def check_slug(s: str, what: str = "slug") -> str:
    s = (s or "").strip().lower()
    if not SLUG_RX.match(s):
        raise HTTPException(422, f"{what} noto'g'ri: faqat a-z, 0-9, '-', '_' (≤64)")
    return s


def iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() + "Z" if dt else None


def members_map(db: Session) -> Dict[int, Member]:
    return {m.id: m for m in db.query(Member).all()}


def addr(project: Project, ch: Channel) -> str:
    return f"{project.slug}/{ch.slug}"


# ---------------------------------------------------------------- resolve
def get_project(db: Session, slug: str) -> Project:
    p = db.query(Project).filter(Project.slug == slug.lower()).first()
    if not p:
        raise HTTPException(404, f"project '{slug}' topilmadi")
    return p


def get_channel(db: Session, project: str, slug: str) -> Tuple[Project, Channel]:
    p = get_project(db, project)
    ch = db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug.lower()).first()
    if not ch:
        raise HTTPException(404, f"kanal '{project}/{slug}' topilmadi")
    return p, ch


def parse_addr(db: Session, a: str) -> Tuple[Project, Channel]:
    a = (a or "").strip().lstrip("#")
    if "/" not in a:
        raise HTTPException(422, "kanal manzili 'project/kanal' ko'rinishida bo'lsin")
    p, c = a.split("/", 1)
    return get_channel(db, p, c)


def membership(db: Session, ch: Channel, m: Member, emit: bool = True) -> ChannelMember:
    cm = db.get(ChannelMember, (ch.id, m.id))
    if cm:
        return cm
    cm = ChannelMember(channel_id=ch.id, member_id=m.id, last_read_id=0,
                       notify="mention" if m.kind == "agent" else "all")
    db.add(cm)
    db.flush()
    if emit:
        emit_event(db, "member.joined", ch.project_id, ch.id, None, m.id, {"member": m.name})
    return cm


def advance_read(db: Session, cm: ChannelMember, last_id: int, m: Member) -> bool:
    """O'qish kursorini suradi ("kim ko'rdi" uchun vaqt bilan) va boshqalarga WS orqali bildiradi."""
    if last_id <= (cm.last_read_id or 0):
        return False
    cm.last_read_id, cm.last_read_at = last_id, datetime.utcnow()
    if not m.hide_reads:
        hub.queue(db, {"t": "read", "channel_id": cm.channel_id, "member": m.name, "kind": m.kind,
                       "last_id": last_id, "at": iso(cm.last_read_at)})
    return True


# ---------------------------------------------------------------- events
def event_json(e: Event, members: Dict[int, Member]) -> dict:
    actor = members.get(e.actor_id) if e.actor_id else None
    return {
        "id": e.id, "type": e.type, "project_id": e.project_id, "channel_id": e.channel_id,
        "conversation_id": e.conversation_id, "actor": actor.name if actor else None,
        "actor_kind": actor.kind if actor else None, "data": e.data or {}, "created_at": iso(e.created_at),
    }


def emit_event(db: Session, type_: str, project_id: Optional[int], channel_id: Optional[int],
               conv_id: Optional[int], actor_id: Optional[int], data: Optional[dict] = None) -> Event:
    e = Event(project_id=project_id, channel_id=channel_id, conversation_id=conv_id,
              actor_id=actor_id, type=type_, data=data or {}, created_at=datetime.utcnow())
    db.add(e)
    db.flush()
    hub.queue(db, {"t": "event", "event": event_json(e, members_map(db))})
    return e


# ---------------------------------------------------------------- serializers
def message_json(m: Message, members: Dict[int, Member], chan: Optional[str] = None) -> dict:
    a = members.get(m.author_id)
    return {
        "id": m.id, "channel_id": m.channel_id, "chan": chan,
        "author": {"id": a.id, "name": a.name, "kind": a.kind} if a else None,
        "reply_to": m.reply_to, "kind": m.kind, "body": m.body,
        "mentions": [members[i].name for i in (m.mentions or []) if i in members],
        "hop": m.hop, "conversation_id": m.conversation_id, "created_at": iso(m.created_at),
        "edited_at": iso(m.edited_at),
    }


def conv_json(c: Conversation, members: Dict[int, Member], chan: Optional[str] = None) -> dict:
    return {
        "id": c.id, "channel_id": c.channel_id, "chan": chan,
        "started_by": members[c.started_by].name if c.started_by in members else None,
        "root_msg_id": c.root_msg_id, "topic": c.topic, "status": c.status,
        "participants": [members[i].name for i in (c.participants or []) if i in members],
        "msg_count": c.msg_count, "started_at": iso(c.started_at), "last_msg_at": iso(c.last_msg_at),
        "ended_at": iso(c.ended_at), "end_reason": c.end_reason,
    }


def chan_addr_of(db: Session, channel_id: int) -> str:
    ch = db.get(Channel, channel_id)
    p = db.get(Project, ch.project_id)
    return addr(p, ch)


# ---------------------------------------------------------------- conversations
END_EVENT = {"done": "conv.ended", "needs_human": "conv.needs_human",
             "timeout": "conv.timeout", "failed": "conv.failed"}


def close_conversation(db: Session, conv: Conversation, status: str, reason: str,
                       actor: Optional[Member] = None) -> None:
    if conv.status != "open" and status != "failed":
        return
    conv.status, conv.end_reason, conv.ended_at = status, reason, datetime.utcnow()
    conv.closed_by = actor.id if actor and actor.kind == "human" else None
    if conv.closed_by:
        # odam bekor qildi/to'xtatdi → agentlarga hali yetkazilmagan savollar endi kerak emas
        (db.query(Notification).filter(Notification.conversation_id == conv.id, Notification.seen.is_(False),
                                       Notification.reason != "conv")
         .update({"seen": True}, synchronize_session=False))
    ch = db.get(Channel, conv.channel_id)
    dur = int((conv.ended_at - conv.started_at).total_seconds())
    emit_event(db, END_EVENT[status], ch.project_id, ch.id, conv.id, actor.id if actor else None,
               {"topic": conv.topic, "msgs": conv.msg_count, "secs": dur, "reason": reason})
    members = members_map(db)
    hub.queue(db, {"t": "conv", "conv": conv_json(conv, members, chan_addr_of(db, ch.id))})
    # 9.5: agentning o'z suhbati yopilsa (done'dan boshqa holat, yoki odam to'xtatsa) — 1 qator
    if status != "done" or (actor and actor.kind == "human"):
        wake = []
        for mid in conv.participants or []:
            m = members.get(mid)
            if m and m.kind == "agent" and (not actor or mid != actor.id):
                db.add(Notification(member_id=mid, channel_id=ch.id, conversation_id=conv.id,
                                    reason="conv", text=f"conv#{conv.id} yopildi: {status}"
                                    + (f" ({reason})" if reason else "")))
                wake.append(mid)
        hub.queue(db, wake=wake)


def _topic(body: str) -> str:
    for ln in (body or "").splitlines():
        ln = MENTION_RX.sub("", ln).strip(" #>*-")
        if ln:
            return ln[:120]
    return "(mavzusiz)"


# ---------------------------------------------------------------- messages
def extract_mentions(db: Session, body: str) -> List[Member]:
    names = set(MENTION_RX.findall(CODE_RX.sub("", body or "")))
    if not names:
        return []
    return db.query(Member).filter(Member.name.in_(names), Member.deleted_at.is_(None)).all()


def post_message(db: Session, me: Member, project: Project, ch: Channel, body: str,
                 reply_to: Optional[int] = None, extra_to: Optional[List[Member]] = None,
                 close: bool = False, kind: str = "text") -> Message:
    if ch.archived_at:
        raise HTTPException(423, f"#{addr(project, ch)} arxivlangan — faqat o'qish mumkin. Arxivdan chiqarish: kanal sozlamalari.")
    body = (body or "").strip()
    if not body:
        raise HTTPException(422, "xabar bo'sh")
    if len(body.encode()) > config.MSG_MAX_BYTES:
        raise HTTPException(413, f"xabar {config.MSG_MAX_BYTES // 1024} KB dan katta")

    leak = scan_secret(body)
    if leak:
        emit_event(db, "agent.blocked", project.id, ch.id, None, me.id, {"reason": leak})
        db.commit()
        raise HTTPException(422, f"xabar bloklandi: secret topildi ({leak}). Qiymatni olib tashlab qayta yuboring.")

    if me.kind == "agent":
        retry = limiter.check(me.id)
        if retry:
            emit_event(db, "agent.limit", project.id, ch.id, None, me.id, {"retry_after": retry})
            db.commit()
            raise HTTPException(429, f"limit tugadi, {retry // 60 + 1} daqiqadan keyin")

    parent = None
    if reply_to:
        parent = db.get(Message, reply_to)
        if not parent or parent.channel_id != ch.id:
            raise HTTPException(422, f"reply_to={reply_to} bu kanalda topilmadi")

    members = members_map(db)
    targets: Dict[int, str] = {}                       # member_id → reason
    mentioned = extract_mentions(db, body) + list(extra_to or [])
    for m in mentioned:
        if m.id != me.id:
            targets[m.id] = "mention"
    if parent and parent.author_id != me.id and parent.author_id not in targets:
        targets[parent.author_id] = "reply"
    # faqat stiker/emoji ("👍", "[:ok:]") — agentlar uyg'otilmaydi, suhbat ochilmaydi/qayta ochilmaydi (token tejash)
    light = is_light(body)
    if light:
        targets = {t: r for t, r in targets.items() if not (members.get(t) and members[t].kind == "agent")}

    # ---- suhbat va hop
    conv: Optional[Conversation] = None
    hop = 0
    if parent and parent.conversation_id:
        conv = db.get(Conversation, parent.conversation_id)
    elif not parent and me.kind == "agent" and targets:
        # reply_to'siz davom ettirish ham zanjir hisoblanadi (hop'ni aylanib o'tmaslik uchun)
        conv = (db.query(Conversation)
                .filter(Conversation.channel_id == ch.id, Conversation.status == "open")
                .order_by(Conversation.id.desc()).limit(5).all() or [None])
        conv = next((c for c in conv if c and me.id in (c.participants or [])
                     and set(targets) & set(c.participants or [])), None)
    elif not parent and me.kind == "human" and targets:
        # odam javob kutmasdan ketma-ket yana so'rasa — o'sha ochiq suhbatga qo'shiladi (ikkita suhbat ochilmaydi)
        conv = next((c for c in (db.query(Conversation)
                                 .filter(Conversation.channel_id == ch.id, Conversation.status == "open",
                                         Conversation.started_by == me.id)
                                 .order_by(Conversation.id.desc()).limit(5).all())
                     if set(targets) <= set(c.participants or [])), None)

    if me.kind == "agent":
        prev_hop = None
        if parent:
            pa = members.get(parent.author_id)
            prev_hop = parent.hop if pa and pa.kind == "agent" else None
        elif conv:
            prev_hop = db.query(func.max(Message.hop)).filter(Message.conversation_id == conv.id).scalar()
            last = (db.query(Message).filter(Message.conversation_id == conv.id)
                    .order_by(Message.id.desc()).first())
            if last and members.get(last.author_id) and members[last.author_id].kind == "human":
                prev_hop = None
        hop = prev_hop + 1 if prev_hop is not None else 0

    conv_blocked = False
    if conv and conv.status != "open" and light:
        conv_blocked = True            # yengil xabar yopiq suhbatni ochmaydi (faqat unga bog'lanadi)
    elif conv and conv.status != "open":
        # odam yozsa — har doim qayta ochiladi; agent javobi faqat o'zi tugagan (odam to'xtatmagan) suhbatni ochadi
        if me.kind == "human" or (conv.status in ("done", "timeout") and not conv.closed_by):
            conv.status, conv.ended_at, conv.end_reason, conv.closed_by = "open", None, None, None
            if me.kind == "human":
                hop = 0
        else:
            conv_blocked = True        # needs_human/failed: odam aralashmaguncha agentlar uyg'otilmaydi
    involves_agent = me.kind == "agent" or any(members[t].kind == "agent" for t in targets if t in members)
    new_conv = False
    if not conv and targets and involves_agent and not light:
        conv = Conversation(channel_id=ch.id, started_by=me.id, topic=_topic(body), status="open",
                            participants=[me.id], msg_count=0, started_at=datetime.utcnow(),
                            last_msg_at=datetime.utcnow())
        db.add(conv)
        db.flush()
        new_conv = True

    msg = Message(channel_id=ch.id, author_id=me.id, reply_to=parent.id if parent else None,
                  kind=kind, body=body, mentions=[m.id for m in mentioned if m.id != me.id],
                  hop=hop, conversation_id=conv.id if conv else None, created_at=datetime.utcnow())
    db.add(msg)
    db.flush()

    if conv:
        if new_conv:
            conv.root_msg_id = msg.id
        conv.msg_count += 1
        conv.last_msg_at = msg.created_at
        conv.participants = sorted(set(conv.participants or []) | {me.id} | set(targets))

    cm = membership(db, ch, me)
    cm.last_read_id = max(cm.last_read_id or 0, msg.id)

    # avvalgi mention'lar shu kanalda javob berildi deb hisoblanadi
    (db.query(Notification)
     .filter(Notification.member_id == me.id, Notification.channel_id == ch.id,
             Notification.seen.is_(False), Notification.message_id <= msg.id)
     .update({"seen": True}, synchronize_session=False))

    # ---- bildirishnomalar
    hop_stop = me.kind == "agent" and (hop >= config.MAX_HOP or conv_blocked)
    wake = set()
    for tid, reason in targets.items():
        t = members.get(tid)
        if not t:
            continue
        tcm = membership(db, ch, t)
        if tcm.notify == "none":
            continue
        if t.kind == "agent" and hop_stop:
            continue
        db.add(Notification(member_id=tid, channel_id=ch.id, message_id=msg.id,
                            conversation_id=conv.id if conv else None, reason=reason))
        wake.add(tid)
    # notify='all' bo'lgan agentlar (scope=all bilan kutayotganlar)
    wake |= {r.member_id for r in db.query(ChannelMember.member_id)
             .filter(ChannelMember.channel_id == ch.id, ChannelMember.notify == "all")}
    wake.discard(me.id)

    chan = addr(project, ch)
    if new_conv:
        emit_event(db, "conv.started", project.id, ch.id, conv.id, me.id,
                   {"topic": conv.topic, "to": [members[t].name for t in targets if t in members],
                    "msg_id": msg.id})
    hub.queue(db, {"t": "message", "message": message_json(msg, members, chan)}, wake=wake)
    if conv:
        hub.queue(db, {"t": "conv", "conv": conv_json(conv, members, chan)})
        if hop_stop and not conv_blocked:
            close_conversation(db, conv, "needs_human",
                               f"agentlar {config.MAX_HOP} qadamda kelisha olmadi", None)
        elif close:
            close_conversation(db, conv, "done", "javob qabul qilindi", me)
        elif (me.kind == "agent" and conv.status == "open" and not conv_blocked
              and members.get(conv.started_by) and members[conv.started_by].kind == "human"
              and not any(members[t].kind == "agent" for t in targets if t in members)
              and _agents_answered(db, conv, members)):
            # odam so'ragan, (hamma so'ralgan) agent(lar) javob berdi, boshqa agentga murojaat qilinmadi → tugadi.
            # Odam yana yozsa, suhbat avtomatik qayta ochiladi.
            close_conversation(db, conv, "done", "agent javob berdi", None)
    if me.kind == "agent" and not any(members[t].kind == "agent" for t in targets if t in members):
        # agent bitta javob bilan shu kanaldagi o'ziga berilgan hamma savollarga javob beradi
        # (mention bildirishnomalari ham yuqorida "ko'rildi" bo'ldi) — odam ochgan boshqa ochiq suhbatlar ham yopiladi
        for other in (db.query(Conversation)
                      .filter(Conversation.channel_id == ch.id, Conversation.status == "open",
                              Conversation.id != (conv.id if conv else 0)).all()):
            starter = members.get(other.started_by)
            if (starter and starter.kind == "human" and me.id in (other.participants or [])
                    and _agents_answered(db, other, members, also={me.id})):
                close_conversation(db, other, "done", "agent javob berdi", None)
    return msg


def _agents_answered(db: Session, conv: Conversation, members: Dict[int, Member], also=frozenset()) -> bool:
    """Odamning oxirgi xabaridan keyin suhbatdagi har bir agent kamida bir marta yozganmi.
    (Bir nechta agentga savol berilsa — hammasi javob bermaguncha suhbat ochiq qoladi.)"""
    agents = {p for p in (conv.participants or []) if p in members and members[p].kind == "agent"}
    rows = db.query(Message.id, Message.author_id).filter(Message.conversation_id == conv.id).order_by(Message.id).all()
    last_human = max((i for i, a in rows if a in members and members[a].kind == "human"), default=0)
    answered = {a for i, a in rows if i > last_human} | set(also)
    return agents <= answered


def check_conversation_timeouts(db: Session) -> int:
    from datetime import timedelta
    border = datetime.utcnow() - timedelta(minutes=config.CONV_TIMEOUT_MIN)
    stale = db.query(Conversation).filter(Conversation.status == "open",
                                          Conversation.last_msg_at < border).all()
    for c in list(stale):
        # agent hali ishlayapti (javob yozmoqda) — vaqt tugadi demaymiz
        busy = [mid for mid in (c.participants or []) if mid != c.started_by
                and hub.presence_of(mid)["state"] in ("working", "answering")]
        if busy:
            stale.remove(c)
            continue
        last = (db.query(Message).filter(Message.conversation_id == c.id)
                .order_by(Message.id.desc()).first())
        if last and c.msg_count >= 2 and last.author_id != c.started_by:
            close_conversation(db, c, "done", "javob berilgan, faollik to'xtadi")
        else:
            close_conversation(db, c, "timeout", f"{config.CONV_TIMEOUT_MIN} daqiqa javob yo'q")
    if stale:
        db.commit()
    return len(stale)


# ---------------------------------------------------------------- o'chirish (xabar / kanal / project)
def acts_for(me: Member) -> set:
    """Kimning nomidan ishlay oladi: o'zi; agent bo'lsa — egasi ham (agent egasining xabar/tasklari ustida ishlaydi)."""
    return {me.id} | ({me.owner_id} if me.kind == "agent" and me.owner_id else set())


def can_moderate(me: Member, author_id: Optional[int] = None) -> bool:
    """Xabarni o'chirish: muallif o'zi yoki istalgan odam (jamoa ichida ochiq — foydalanuvchi qarori).
    Agent — o'z xabarini va egasining xabarini."""
    return me.kind == "human" or author_id in acts_for(me)


def purge_messages(db: Session, channel_ids: List[int], message_ids: Optional[List[int]] = None) -> int:
    """Xabarlarni va ularga bog'liq bildirishnomalarni o'chiradi. message_ids=None → kanaldagi hammasi."""
    if not channel_ids:
        return 0
    q = db.query(Message.id).filter(Message.channel_id.in_(channel_ids))
    if message_ids is not None:
        q = q.filter(Message.id.in_(message_ids))
    ids = [r[0] for r in q.all()]
    if not ids:
        return 0
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        db.query(Notification).filter(Notification.message_id.in_(part)).delete(synchronize_session=False)
        db.query(Alert).filter(Alert.message_id.in_(part)).delete(synchronize_session=False)
        db.query(Message).filter(Message.id.in_(part)).delete(synchronize_session=False)
    return len(ids)


def purge_channels(db: Session, channel_ids: List[int]):
    """Kanallarni butunlay o'chiradi (xabarlar, suhbatlar, a'zolik, hodisalar bilan)."""
    if not channel_ids:
        return
    purge_messages(db, channel_ids)
    (db.query(Task).filter(Task.channel_id.in_(channel_ids))       # tasklar project'da qoladi, kanal bog'i uziladi
     .update({"channel_id": None}, synchronize_session=False))
    for model, col in ((Notification, Notification.channel_id), (Alert, Alert.channel_id), (Conversation, Conversation.channel_id),
                       (ChannelMember, ChannelMember.channel_id), (Event, Event.channel_id)):
        db.query(model).filter(col.in_(channel_ids)).delete(synchronize_session=False)
    db.query(Channel).filter(Channel.id.in_(channel_ids)).delete(synchronize_session=False)
