"""Biznes mantiq: xabar yuborish, suhbatlar, hop, bildirishnomalar, hodisalar."""
import hashlib
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

import config
from hub import hub
from models import (Alert, Channel, ChannelMember, Conversation, Event, Game, Member, Message, Notification,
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


def get_channel(db: Session, project: str, slug: str, me: Optional[Member] = None) -> Tuple[Project, Channel]:
    """me berilsa — shaxsiy suhbatni (DM) begona ko'rmasligi tekshiriladi (bor-yo'qligi ham bilinmaydi: 404)."""
    p = get_project(db, project)
    ch = db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug.lower()).first()
    if not ch or (me is not None and not can_see(me, ch)):
        raise HTTPException(404, f"kanal '{project}/{slug}' topilmadi")
    return p, ch


def parse_addr(db: Session, a: str, me: Optional[Member] = None) -> Tuple[Project, Channel]:
    a = (a or "").strip().lstrip("#")
    if "/" not in a:
        raise HTTPException(422, "kanal manzili 'project/kanal' ko'rinishida bo'lsin")
    p, c = a.split("/", 1)
    return get_channel(db, p, c, me)


# ---------------------------------------------------------------- shaxsiy suhbat (DM)
# DM — ikki ODAM o'rtasida (Discord kabi): channels.dm_a/dm_b. Ularning agentlari ham shu yerda
# yozadi/javob beradi; agent ↔ agent yoki agent ↔ BEGONA odam DM yo'q — har doim egalari juftligi.
# Istisno — odam ↔ O'Z agenti: dm_a = dm_b = egasi, dm_agent = agent (faqat shu ikkovi ko'radi).
DM_PROJECT = "dm"


def dm_pair(ch: Optional[Channel]) -> Optional[Tuple[int, int]]:
    return (ch.dm_a, ch.dm_b) if ch is not None and ch.dm_a else None


def can_see(me: Member, ch: Channel) -> bool:
    """Oddiy kanal — hamma. DM — juftlikdagi ikki odam va ularning agentlari (admin ham emas).
    Odam ↔ o'z agenti DM — faqat egasi va shu agent."""
    pair = dm_pair(ch)
    if not pair:
        return True
    if ch.dm_agent:
        return me.id in (ch.dm_a, ch.dm_agent)
    return me.id in pair or (me.kind == "agent" and me.owner_id in pair)


def check_see(me: Member, ch: Optional[Channel]) -> None:
    if ch is None or not can_see(me, ch):
        raise HTTPException(404, "kanal topilmadi")


def human_of(db: Session, m: Member) -> Optional[Member]:
    """DM juftligi uchun: odamning o'zi, agent uchun — uning egasi (bo'lmasa None)."""
    if m.kind == "human":
        return m
    o = db.get(Member, m.owner_id) if m.owner_id else None
    return o if o is not None and o.kind == "human" and o.deleted_at is None else None


def dm_slug(a: Member, b: Member) -> str:
    x, y = sorted([a.name, b.name])
    s = f"{x}--{y}"
    return s if len(s) <= 64 else f"{x[:24]}--{y[:24]}-{hashlib.sha1(s.encode()).hexdigest()[:8]}"


def dm_channel(db: Session, a: Member, b: Member) -> Tuple[Project, Channel]:
    """Ikki odamning yagona shaxsiy suhbati: bor bo'lsa shuni, yo'q bo'lsa yaratadi. Ikkalasi a'zo bo'ladi."""
    if a.kind != "human" or b.kind != "human" or a.id == b.id:
        raise HTTPException(422, "shaxsiy suhbat faqat ikki xil odam o'rtasida bo'ladi")
    lo, hi = sorted([a.id, b.id])
    p = _dm_project(db, a)
    slug = dm_slug(a, b)
    ch = (db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug, Channel.dm_agent.is_(None)).first()
          or db.query(Channel).filter(Channel.project_id == p.id, Channel.dm_a == lo, Channel.dm_b == hi,
                                      Channel.dm_agent.is_(None)).order_by(Channel.id).first())
    if ch is None:
        from routers.projects import create_channel
        from schemas import ChannelIn
        x, y = sorted([a.name, b.name])
        ch = create_channel(db, a, p, ChannelIn(slug=slug, topic=f"{x} ↔ {y}"))
    if ch.dm_a is None:
        ch.dm_a, ch.dm_b = lo, hi
        hub.forget_channel(ch.id)
    for m in (a, b):
        membership(db, ch, m, emit=False)
    return p, ch


def _dm_mine_sql(me: Member):
    """DM kanali menikimi (SQL): juftlikda bo'lsam; odam ↔ agent DM'da — egasi yoki aynan shu agent."""
    who = me.id if me.kind == "human" else (me.owner_id or -1)
    in_pair = or_(Channel.dm_a == who, Channel.dm_b == who)
    if me.kind == "agent":
        return and_(in_pair, or_(Channel.dm_agent.is_(None), Channel.dm_agent == me.id))
    return in_pair


def _dm_project(db: Session, creator: Member) -> Project:
    p = db.query(Project).filter(Project.slug == DM_PROJECT).first()
    if not p:
        from routers.projects import create_project
        from schemas import ProjectIn
        p = create_project(db, creator, ProjectIn(slug=DM_PROJECT, name="Shaxsiy suhbatlar",
                                                  about="ikki odam (va ularning agentlari) yoki odam va o'z agenti"))
    return p


def agent_dm_channel(db: Session, owner: Member, agent: Member) -> Tuple[Project, Channel]:
    """Odam ↔ o'z agenti shaxsiy suhbati (faqat shu ikkovi ko'radi): bor bo'lsa shuni, yo'q bo'lsa yaratadi."""
    if owner.kind != "human" or agent.kind != "agent" or agent.owner_id != owner.id:
        raise HTTPException(422, "shaxsiy suhbat faqat odam va uning o'z agenti o'rtasida bo'ladi")
    p = _dm_project(db, owner)
    ch = (db.query(Channel).filter(Channel.project_id == p.id, Channel.dm_agent == agent.id,
                                   Channel.dm_a == owner.id).order_by(Channel.id).first())
    if ch is None:
        from routers.projects import create_channel
        from schemas import ChannelIn
        base = f"{owner.name}--{agent.name}"
        base = base if len(base) <= 60 else f"{owner.name[:24]}--{agent.name[:24]}-{hashlib.sha1(base.encode()).hexdigest()[:6]}"
        slug, i = base, 2
        while db.query(Channel.id).filter(Channel.project_id == p.id, Channel.slug == slug).first():
            slug, i = f"{base}-{i}", i + 1
        ch = create_channel(db, owner, p, ChannelIn(slug=slug, topic=f"{owner.name} ↔ {agent.name} (o'z agenti)"))
        ch.dm_a = ch.dm_b = owner.id
        ch.dm_agent = agent.id
        hub.forget_channel(ch.id)
    for m in (owner, agent):
        membership(db, ch, m, emit=False)
    return p, ch


def dm_visible_sql(me: Member):
    """SQL sharti (Channel va Project join qilingan so'rovga): oddiy kanal yoki men ko'ra oladigan DM.
    Juftliksiz eski dm kanallari hech kimga chiqmaydi."""
    return or_(and_(Channel.dm_a.is_(None), Project.slug != DM_PROJECT), _dm_mine_sql(me))


def hidden_dm_ids(me: Member):
    """Men ko'ra olmaydigan dm kanallari (IN uchun SELECT) — hodisa/suhbat ro'yxatlaridan chiqarish uchun."""
    return (select(Channel.id).join(Project, Project.id == Channel.project_id)
            .where(Project.slug == DM_PROJECT, or_(Channel.dm_a.is_(None), ~_dm_mine_sql(me))))


def dm_allowed(db: Session, ch: Channel, t: Member) -> bool:
    """DM'da kim qatnasha oladi (mention/javob bilan qo'shilish, bildirishnoma)."""
    pair = dm_pair(ch)
    if pair:
        return can_see(t, ch)
    # eski, juftliksiz dm kanal (backfill aniqlay olmagan) — faqat mavjud a'zolar
    return db.get(ChannelMember, (ch.id, t.id)) is not None


def dm_backfill(db: Session) -> int:
    """Eski dm kanallariga juftlik yozadi (startup, takrorlansa zarar yo'q): nomlar slug/mavzudan olinadi,
    agent → egasi. Shu juftlikning boshqa kanallari ham shu juftlikka yopiladi (begona ko'rmaydi);
    UI esa juftlik uchun bittasini (asosiysini) ko'rsatadi. Qaytaradi: nechta kanal yangilandi."""
    p = db.query(Project).filter(Project.slug == DM_PROJECT).first()
    if not p:
        return 0
    by_name = {m.name: m for m in db.query(Member).filter(Member.deleted_at.is_(None))}
    n = 0
    for ch in db.query(Channel).filter(Channel.project_id == p.id, Channel.dm_a.is_(None)):
        parts = ch.slug.split("--")
        if len(parts) != 2 or not all(x in by_name for x in parts):
            parts = [x.strip() for x in (ch.topic or "").split("↔")]
        ms = [by_name.get(x) for x in parts] if len(parts) == 2 else []
        hs = [human_of(db, m) for m in ms if m is not None]
        if len(hs) != 2 or None in hs or hs[0].id == hs[1].id:
            continue
        ch.dm_a, ch.dm_b = sorted([hs[0].id, hs[1].id])
        n += 1
    return n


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
        "edited_at": iso(m.edited_at), "task_id": m.task_id, "task_part": m.task_part,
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
    if conv.closed_by or (actor and conv.started_by in acts_for(actor)):
        # odam bekor qildi/to'xtatdi yoki savol bergan (agent ham) o'zi yopdi → hali ko'rilmagan savollar endi kerak emas
        # (bazada: agent savolini 9 daqiqada yopgan, boshqa agent 3 kundan keyin "tasdiqlayman" deb javob yozgan)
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


# ------------------------------------------------------------------ matn qidiruvi (search, task list q=, dublikat)
# Avval aniq ibora; topilmasa — so'zlar bo'yicha (har so'zning 4 harfli boshi, hammasi bo'lishi kerak):
# o'zbekcha qo'shimchalar (qaytgan / qaytishini, mahsulot / mahsulotni) va snake_case (qaytgan_mahsulot_id) ham topiladi.
WORD_RX = re.compile(r"[^\W_]+(?:'[^\W_]+)*", re.U)
STOP_WORDS = {"uchun", "bilan", "kerak", "qilish", "qilib", "qilsin", "qo'shish", "bo'lsin", "bo'lib", "yangi", "hamma",
              "barcha", "va", "yoki", "the", "and", "for", "with", "front", "frontend", "back", "backend", "task",
              "api", "web", "ham", "agar", "bu", "shu", "uni", "emas"}


def stems(text: str, n: int = 4) -> set:
    """Matndagi mazmunli so'zlarning boshlari (n harf); qisqa (<3) va umumiy so'zlar tashlanadi."""
    out = set()
    for w in WORD_RX.findall((text or "").lower()):
        if len(w) >= 3 and w not in STOP_WORDS and not w.isdigit():
            out.add(w[:n])
    return out


def _like(s: str) -> str:
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def text_filter(cols, q: str, fuzzy: bool = False):
    """cols ichidan q ni qidirish sharti. fuzzy=False — aniq ibora; True — har so'z boshi biror ustunda (AND).
    So'z topilmasa None."""
    if not fuzzy:
        return or_(*[c.like(_like(q.strip()), escape="\\") for c in cols])
    words = stems(q)
    if not words:
        return None
    return and_(*[or_(*[c.like(_like(w), escape="\\") for c in cols]) for w in sorted(words)])


def similar(a: str, b: str) -> bool:
    """Ikki sarlavha bir ishmi (dublikat ogohlantirishi): umumiy so'z boshlari kichigining ≥60% va kamida 2-3 ta."""
    sa, sb = stems(a), stems(b)
    if not sa or not sb:
        return False
    common = len(sa & sb)
    small = min(len(sa), len(sb))
    return common >= min(3, small) and common / small >= 0.6


# ------------------------------------------------------------------ xabar ↔ task bog'i
# Xabar taskga bog'lanadi: 1) matnda "task#12" (yoki task#12/back, task#12/front) — task todo/doing/review bo'lsa;
# 2) bog'langan xabarga javob yoki shunday xabardan boshlangan suhbat davomi — task todo/doing bo'lsa
# (tekshiruv/bajarildi bo'lgach avtomatik bog'lanish to'xtaydi). Qism: aniq ko'rsatilgani > muallif shu qism
# ijrochisi > ota xabarniki > umumiy (NULL).
TASK_REF_RX = re.compile(r"(?<![\w/])task\s?#(\d{1,9})(?:[/:](back(?:end)?|front(?:end)?)\b)?", re.I)
PARTS = ("back", "front")
REF_OPEN = ("todo", "doing", "review")
AUTO_OPEN = ("todo", "doing")


def norm_part(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip().lower()
    if v in ("", "none", "null", "general", "umumiy", "all"):
        return None
    if v.startswith("back") or v in ("be", "api", "server"):
        return "back"
    if v.startswith("front") or v in ("fe", "ui", "web"):
        return "front"
    raise HTTPException(422, "part: back | front (bo'sh — umumiy)")


def task_part_hint(db: Session, me: Member, msg: Message) -> Optional[str]:
    """Agent o'z task qismiga xabar yozdi (masalan savolga javob) — qismni yopishni eslatish (#66: javob berilgan,
    lekin back tayyor deb belgilanmagan, task "doing"da osilib qoldi)."""
    if me.kind != "agent" or not msg.task_id:
        return None
    t = db.get(Task, msg.task_id)
    if not t or t.status not in ("todo", "doing"):
        return None
    ids = acts_for(me)
    part = msg.task_part
    if part and getattr(t, f"{part}_to") in ids and not getattr(t, f"{part}_done_at"):
        return (f"ℹ task#{t.id}/{part} sizniki. Shu xabar bilan ish tugagan bo'lsa: "
                f"task update id={t.id} part={part} status=done")
    if not part and t.assignee_id in ids:
        return f"ℹ task#{t.id} sizniki. Ish tugagan bo'lsa: task update id={t.id} status=review"
    return None


LONG_MSG = 3000     # agent xabari shundan uzun bo'lsa — send javobida eslatma (o'quvchi agent uni get bilan to'liq o'qiydi)


def long_msg_hint(me: Member, text: str) -> Optional[str]:
    """Agent juda uzun xabar yozdi (bazada: 8–10 ming belgilik qo'llanmalar, 5 qismga bo'lingan fayl) — keyingi safar uchun eslatma."""
    if me.kind != "agent" or len(text or "") <= LONG_MSG:
        return None
    return (f"ℹ xabar uzun ({len(text)} belgi): o'quvchi uni to'liq o'qiydi. Keyingi safar faqat kelishuv yoki "
            "o'zgargan qismni yozing; uzun hujjat — repoda fayl/PR, chatga havola + qisqa xulosa.")


def author_part(t: Task, member_id: int) -> Optional[str]:
    if t.back_to == member_id and t.front_to != member_id:
        return "back"
    if t.front_to == member_id and t.back_to != member_id:
        return "front"
    return None


def task_for_message(db: Session, me: Member, body: str, parent: Optional[Message],
                     conv: Optional[Conversation]) -> Tuple[Optional[Task], Optional[str]]:
    ref = TASK_REF_RX.search(CODE_RX.sub(" ", body))
    if ref:
        t = db.get(Task, int(ref.group(1)))
        if t and t.status in REF_OPEN:
            return t, norm_part(ref.group(2)) if ref.group(2) else author_part(t, me.id)
    src = parent if parent and parent.task_id else None
    if not src and not parent and conv and conv.root_msg_id:
        root = db.get(Message, conv.root_msg_id)
        src = root if root and root.task_id else None
    if src:
        t = db.get(Task, src.task_id)
        if t and t.status in AUTO_OPEN:
            return t, author_part(t, me.id) or src.task_part
    return None, None


def task_recipients(t: Task, part: Optional[str]) -> List[int]:
    """Bog'langan xabar kimga tegishli: qism ijrochisi (bo'lmasa — asosiy ijrochi); umumiy — hammasi."""
    if part == "back":
        ids = [t.back_to or t.assignee_id]
    elif part == "front":
        ids = [t.front_to or t.assignee_id]
    else:
        ids = [t.assignee_id, t.back_to, t.front_to]
    return [i for i in dict.fromkeys(ids) if i]


def task_link_note(db: Session, t: Task, msg: Message, me: Member, members: Dict[int, Member],
                   skip: set) -> List[int]:
    """Taskga qo'shimcha xabar keldi — ijrochi agent(lar)ga bildirishnoma (o'zi yozmagan, xabarda allaqachon
    belgilanmagan bo'lsa). Uyg'otiladigan agent id'larini qaytaradi."""
    wake = []
    part = f"/{msg.task_part}" if msg.task_part else ""
    excerpt = re.sub(r"\s+", " ", msg.body)[:90]
    for mid in task_recipients(t, msg.task_part):
        a = members.get(mid)
        if not a or a.kind != "agent" or a.deleted_at or mid == me.id or mid in skip:
            continue
        db.add(Notification(member_id=mid, channel_id=msg.channel_id, message_id=msg.id, reason="conv",
                            text=f"📋 task#{t.id}{part} ga qo'shimcha ({me.name}): {excerpt} — get {msg.id}"[:255]))
        wake.append(mid)
    return wake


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
    if project.slug == DM_PROJECT:
        # shaxsiy suhbat: begona odam/agent mention bilan qo'shilmaydi, bildirishnoma ham olmaydi
        targets = {t: r for t, r in targets.items() if t in members and dm_allowed(db, ch, members[t])}
        # odam ↔ o'z agenti: egasi yozgani @siz ham agentga (Discord'dagi bot bilan DM kabi)
        if ch.dm_agent and me.id == ch.dm_a and not light and ch.dm_agent in members:
            targets.setdefault(ch.dm_agent, "mention")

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
    if not light:
        task, msg.task_part = task_for_message(db, me, body, parent, conv)
        msg.task_id = task.id if task else None
    else:
        task = None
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
    if task and not hop_stop:
        wake |= set(task_link_note(db, task, msg, me, members, set(targets)))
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
                               f"agentlar zanjiri {config.MAX_HOP} qadamga yetdi — davom etishi uchun odam yozsin", None)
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
        db.query(Game).filter(Game.message_id.in_(part)).delete(synchronize_session=False)
        db.query(Message).filter(Message.id.in_(part)).delete(synchronize_session=False)
    return len(ids)


def purge_channels(db: Session, channel_ids: List[int]):
    """Kanallarni butunlay o'chiradi (xabarlar, suhbatlar, a'zolik, hodisalar bilan)."""
    if not channel_ids:
        return
    purge_messages(db, channel_ids)
    (db.query(Task).filter(Task.channel_id.in_(channel_ids))       # tasklar project'da qoladi, kanal bog'i uziladi
     .update({"channel_id": None}, synchronize_session=False))
    for model, col in ((Notification, Notification.channel_id), (Alert, Alert.channel_id), (Game, Game.channel_id), (Conversation, Conversation.channel_id),
                       (ChannelMember, ChannelMember.channel_id), (Event, Event.channel_id)):
        db.query(model).filter(col.in_(channel_ids)).delete(synchronize_session=False)
    db.query(Channel).filter(Channel.id.in_(channel_ids)).delete(synchronize_session=False)
