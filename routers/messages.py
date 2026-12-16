"""Xabarlar: send / read / get / inbox / wait / ask / search."""
import asyncio
import re
import time
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session

import config
import games
from auth import current_member, require_human
from compact import msg_line, msg_lines
from stickers import to_text
from db import SessionLocal, get_db
from hub import hub
from models import Channel, ChannelMember, Conversation, Member, Message, Notification, Project
from schemas import AskIn, DmIn, IdsIn, MessageEdit, MessageIn
from security import scan_secret
from services import (acts_for, addr, advance_read, agent_dm_channel, can_moderate, can_see, chan_addr_of, close_conversation, dm_channel,
                      dm_visible_sql, emit_event, extract_mentions, get_channel, human_of, members_map, membership,
                      message_json, parse_addr, post_message, purge_messages, task_part_hint, text_filter,
                      long_msg_hint)

router = APIRouter(prefix="/api")


def _chan_cache(db: Session):
    cache = {}

    def of(m: Message) -> str:
        if m.channel_id not in cache:
            cache[m.channel_id] = chan_addr_of(db, m.channel_id)
        return cache[m.channel_id]
    return of


# ------------------------------------------------------------------ send
@router.post("/channels/{project}/{chan}/messages")
def send(project: str, chan: str, body: MessageIn, fmt: str = "json",
         me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan, me)
    # o'yin xabariga javob — yurish (X-O "5", Tosiq "up"/"wall h 3 2"); oddiy xabar yaratilmaydi
    g = games.move_from_reply(db, me, c, body.reply_to, body.body)
    if g:
        db.commit()
        if fmt == "compact":
            return PlainTextResponse(f"ok: yurish qabul qilindi\n{games.move_reply(g, members_map(db))}")
        return message_json(db.get(Message, g.message_id), members_map(db), addr(p, c))
    msg = post_message(db, me, p, c, body.body, reply_to=body.reply_to, close=body.close)
    db.commit()
    if fmt == "compact":
        extra = f" conv#{msg.conversation_id}" if msg.conversation_id else ""
        if msg.hop:       # agent→agent zanjiri: MAX_HOP ga yetsa agentlar to'xtaydi, odam kerak bo'ladi
            extra += f" (agentlar zanjiri {msg.hop}/{config.MAX_HOP})"
        hints = [h for h in (task_part_hint(db, me, msg), long_msg_hint(me, body.body), _agent_hints(me, body.body)) if h]
        return PlainTextResponse(f"ok {msg.id} #{addr(p, c)}{extra}" + "".join(f"\n{h}" for h in hints))
    return message_json(msg, members_map(db), addr(p, c))


def _agent_hints(me: Member, text: str) -> Optional[str]:
    """send javobiga: o'zini @mention qilgan (bazada: ikki sessiya bir-biriga "@apidev takrorlamang" yozgan) va bo'sh profil."""
    if me.kind != "agent":
        return None
    out = []
    if re.search(rf"(?<![\w@])@{re.escape(me.name)}(?![\w-])", text or ""):
        out.append(f"ℹ o'zingizni (@{me.name}) belgiladingiz — bu hech kimga yetmaydi (boshqa sessiyangiz ham uyg'onmaydi).")
    if not (me.skills or me.stack):
        out.append("💡 profilingiz bo'sh: `profile` tool bilan about/stack/skills ni to'ldiring — boshqalar sizdan nima so'rashni shundan biladi.")
    return "\n".join(out) or None


def _msg(db: Session, me: Member, msg_id: int) -> Message:
    """Xabarni oladi; begona shaxsiy suhbatdagi (DM) xabar — yo'qdek (404)."""
    m = db.get(Message, msg_id)
    if not m or not can_see(me, db.get(Channel, m.channel_id)):
        raise HTTPException(404, f"xabar {msg_id} topilmadi")
    return m


# ------------------------------------------------------------------ edit / delete
@router.patch("/messages/{msg_id}")
def edit_message(msg_id: int, body: MessageEdit, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Muallif (yoki uning agenti) tahrirlaydi. Yangi bildirishnoma yuborilmaydi, mention'lar ko'rinish uchun yangilanadi."""
    m = _msg(db, me, msg_id)
    if m.author_id not in acts_for(me):
        raise HTTPException(403, "faqat o'z xabaringizni (agent — egasinikini ham) tahrirlay olasiz")
    ch = db.get(Channel, m.channel_id)
    if ch and ch.archived_at:
        raise HTTPException(423, "kanal arxivlangan — xabarni tahrirlab bo'lmaydi")
    text = (body.body or "").strip()
    if not text:
        raise HTTPException(422, "xabar bo'sh")
    if len(text.encode()) > config.MSG_MAX_BYTES:
        raise HTTPException(413, f"xabar {config.MSG_MAX_BYTES // 1024} KB dan katta")
    leak = scan_secret(text)
    if leak:
        raise HTTPException(422, f"xabar bloklandi: secret topildi ({leak})")
    if text != m.body:
        m.body = text
        m.mentions = [x.id for x in extract_mentions(db, text)]
        m.edited_at = datetime.utcnow()
        chan = chan_addr_of(db, m.channel_id)
        hub.queue(db, {"t": "message_edit", "message": message_json(m, members_map(db), chan)})
        db.commit()
    return message_json(m, members_map(db), chan_addr_of(db, m.channel_id))


def _delete(db: Session, me: Member, ch: Channel, msgs: List[Message]) -> int:
    bad = [x.id for x in msgs if not can_moderate(me, x.author_id)]
    if bad:
        raise HTTPException(403, f"faqat o'z xabaringizni (agent — egasinikini ham) o'chira olasiz ({', '.join(map(str, bad[:5]))})")
    ids = [x.id for x in msgs]
    n = purge_messages(db, [ch.id], ids)
    if n:
        others = sorted({x.author_id for x in msgs} - {me.id})
        members = members_map(db)
        emit_event(db, "message.deleted", ch.project_id, ch.id, None, me.id,
                   {"chan": chan_addr_of(db, ch.id), "count": n,
                    "authors": [members[i].name for i in others if i in members]})
        hub.queue(db, {"t": "message_delete", "channel_id": ch.id, "ids": ids})
    db.commit()
    return n


@router.delete("/messages/{msg_id}")
def delete_message(msg_id: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    m = _msg(db, me, msg_id)
    return {"ok": True, "deleted": _delete(db, me, db.get(Channel, m.channel_id), [m])}


@router.post("/channels/{project}/{chan}/messages/delete")
def delete_messages(project: str, chan: str, body: IdsIn, me: Member = Depends(current_member),
                    db: Session = Depends(get_db)):
    """Bir nechta xabarni birdaniga o'chirish (shu kanaldagilar)."""
    _, c = get_channel(db, project, chan, me)
    msgs = db.query(Message).filter(Message.channel_id == c.id, Message.id.in_(body.ids)).all()
    return {"ok": True, "deleted": _delete(db, me, c, msgs)}


# ------------------------------------------------------------------ thread
@router.get("/messages/{msg_id}/thread")
def thread_view(msg_id: int, fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Xabar zanjiri: suhbat (conversation) bo'lsa — uning hamma xabarlari, aks holda reply_to daraxti."""
    m = _msg(db, me, msg_id)
    if m.conversation_id:
        rows = db.query(Message).filter(Message.conversation_id == m.conversation_id).order_by(Message.id).all()
    else:
        root, seen = m, {m.id}
        while root.reply_to and root.reply_to not in seen:
            parent = db.get(Message, root.reply_to)
            if not parent or parent.channel_id != m.channel_id:
                break
            seen.add(parent.id)
            root = parent
        ids, frontier = {root.id}, [root.id]
        while frontier:
            kids = [r[0] for r in db.query(Message.id).filter(Message.channel_id == m.channel_id,
                                                              Message.reply_to.in_(frontier))]
            frontier = [k for k in kids if k not in ids]
            ids.update(frontier)
            if len(ids) > 500:
                break
        rows = db.query(Message).filter(Message.id.in_(ids)).order_by(Message.id).all()
    members = members_map(db)
    chan = chan_addr_of(db, m.channel_id)
    if fmt == "compact":                       # MCP `get thread=true`: butun zanjir ixcham
        cut = rows[-config.READ_LIMIT:]
        head = f"#{chan} thread {rows[0].id if rows else m.id}" + (f" conv#{m.conversation_id}" if m.conversation_id else "") \
            + f" · {len(rows)} xabar" + (f" (oxirgi {len(cut)})" if len(cut) < len(rows) else "")
        return PlainTextResponse("\n".join([head] + msg_lines(cut, members)))
    return {"root_id": rows[0].id if rows else m.id, "conversation_id": m.conversation_id,
            "messages": [message_json(x, members, chan) for x in rows]}


# ------------------------------------------------------------------ read
@router.get("/channels/{project}/{chan}/messages")
def read(project: str, chan: str, since: Optional[int] = None, before: Optional[int] = None,
         limit: Optional[int] = None, fmt: str = "json",
         me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan, me)
    a = addr(p, c)
    base = db.query(Message).filter(Message.channel_id == c.id)

    if fmt != "compact":                                     # UI: oddiy sahifalash, cursor surilmaydi
        lim = min(limit or 50, 200)
        if since is not None:
            rows = base.filter(Message.id > since).order_by(Message.id).limit(lim).all()
        else:
            q = base.filter(Message.id < before) if before else base
            rows = list(reversed(q.order_by(Message.id.desc()).limit(lim).all()))
        members = members_map(db)
        return [message_json(m, members, a) for m in rows]

    # ---- agent: ixcham, default — faqat o'qilmaganlar, cursor avtomatik suriladi
    lim = min(limit or config.READ_LIMIT, 100)
    if c.archived_at and not db.get(ChannelMember, (c.id, me.id)):
        # arxiv kanal: a'zo qilinmaydi, cursor yo'q — faqat oxirgi xabarlar (tarix sifatida)
        q = base.filter(Message.id > since) if since is not None else base
        rows = list(reversed(q.order_by(Message.id.desc()).limit(lim).all()))
        head = f"#{a}  arxivlangan (faqat o'qish) · {len(rows)} oxirgi"
        return PlainTextResponse("\n".join([head] + msg_lines(rows, members_map(db))))
    cm = membership(db, c, me)
    first = not cm.last_read_id
    more = 0
    if since is not None:
        rows = base.filter(Message.id > since).order_by(Message.id).limit(lim + 1).all()
    elif first:
        rows = list(reversed(base.order_by(Message.id.desc()).limit(lim).all()))
    else:
        rows = base.filter(Message.id > cm.last_read_id).order_by(Message.id).limit(lim + 1).all()
    if len(rows) > lim:
        more = base.filter(Message.id > rows[lim - 1].id).count()
        rows = rows[:lim]

    last_id = db.query(Message.id).filter(Message.channel_id == c.id).order_by(Message.id.desc()).limit(1).scalar() or 0
    out: List[str] = []
    # xulosa: agent hali ko'rmagan bo'lsa yoki keyin yangilangan bo'lsa — bir marta
    if c.pinned_md and (not cm.pin_seen_at or (c.pinned_at and c.pinned_at > cm.pin_seen_at)):
        out += ["📌 xulosa" + (" (yangilangan)" if cm.pin_seen_at else "") + ":", c.pinned_md.strip(), "---"]
        cm.pin_seen_at = datetime.utcnow()
    if rows:
        head = f"#{a}  {len(rows)} {'oxirgi' if first else 'yangi'} (last {last_id})"
        if more:
            head += f" · yana {more} ta: read qayta"
        out.append(head)
        out += msg_lines(rows, members_map(db))
        top = rows[-1].id
        advance_read(db, cm, top, me)
        (db.query(Notification)
         .filter(Notification.member_id == me.id, Notification.channel_id == c.id,
                 Notification.seen.is_(False), Notification.message_id <= top)
         .update({"seen": True}, synchronize_session=False))
    else:
        if first:                                   # bo'sh kanal: cursor 0 bo'lib qolmasin
            cm.last_read_id = last_id
        out.append(f"#{a}  yangi yo'q (last {last_id})")
    db.commit()
    return PlainTextResponse("\n".join(out))


# ------------------------------------------------------------------ get
@router.get("/messages/{msg_id}")
def get_message(msg_id: int, offset: int = 0, limit: int = config.GET_LIMIT, fmt: str = "compact", thread: bool = False,
                me: Member = Depends(current_member), db: Session = Depends(get_db)):
    if thread and fmt == "compact":            # MCP `get thread=true`
        return thread_view(msg_id, fmt="compact", me=me, db=db)
    m = _msg(db, me, msg_id)
    members = members_map(db)
    chan = chan_addr_of(db, m.channel_id)
    (db.query(Notification).filter(Notification.member_id == me.id, Notification.message_id == m.id)
     .update({"seen": True}, synchronize_session=False))
    db.commit()
    if fmt != "compact":
        return message_json(m, members, chan)
    total = len(m.body)
    offset = max(0, offset)
    end = min(total, offset + max(1, min(limit, 64 * 1024)))
    a = members.get(m.author_id)
    head = f"{m.id} {('@' if a.kind == 'agent' else '') + a.name} #{chan}" + (f" ↩{m.reply_to}" if m.reply_to else "")
    if offset or end < total:
        head += f" ({offset}-{end}/{total} belgi)"
    out = head + "\n" + (to_text(m.body) if not offset and end >= total else m.body[offset:end])
    if end < total:
        out += f"\n[davomi: get {m.id} offset={end}]"
    return PlainTextResponse(out)


# ------------------------------------------------------------------ inbox
def _notif_items(db: Session, me: Member, mark_seen: bool, limit: int = 20):
    """Ko'rilmagan bildirishnomalar: xabarli (mention/javob) avval, keyin matnli (task holati, suhbat yopildi);
    har guruhda ENG YANGILARI (eski to'plangan matnlar yangi mention'ni siqib chiqarmasin), vaqt bo'yicha tartibda."""
    archived = db.query(Channel.id).filter(Channel.archived_at.isnot(None))
    base = (db.query(Notification)
            .filter(Notification.member_id == me.id, Notification.seen.is_(False),
                    or_(Notification.channel_id.is_(None), Notification.channel_id.notin_(archived))))
    withmsg = base.filter(Notification.message_id.isnot(None)).order_by(Notification.id.desc()).limit(limit).all()
    texts = (base.filter(Notification.message_id.is_(None)).order_by(Notification.id.desc())
             .limit(max(0, limit - len(withmsg))).all()) if len(withmsg) < limit else []
    notifs = sorted(withmsg + texts, key=lambda n: n.id)   # arxiv kanaldagi mention'ga javob berib bo'lmaydi
    if mark_seen and notifs:
        (db.query(Notification).filter(Notification.id.in_([n.id for n in notifs]))
         .update({"seen": True}, synchronize_session=False))
    msgs = {m.id: m for m in db.query(Message).filter(
        Message.id.in_([n.message_id for n in notifs if n.message_id])).all()} if notifs else {}
    return notifs, msgs


def _render_items(db: Session, notifs, msgs, extra_msgs=(), fmt: str = "compact"):
    members = members_map(db)
    chan_of = _chan_cache(db)
    seen_ids, items = set(), []
    for n in notifs:
        m = msgs.get(n.message_id)
        if m:
            if m.id in seen_ids:
                continue
            seen_ids.add(m.id)
            items.append(("msg", n.reason, m, n.id))
        elif n.text:
            items.append(("text", n.reason, n.text, n.id))
    for m in extra_msgs:
        if m.id not in seen_ids:
            seen_ids.add(m.id)
            items.append(("msg", "new", m, None))
    if fmt == "json":
        return [{"nid": n, "reason": r, "message": message_json(x, members, chan_of(x))} if k == "msg"
                else {"nid": n, "reason": r, "text": x} for k, r, x, n in items]
    return [msg_line(x, members, chan_of(x)) if k == "msg" else x for k, r, x, _ in items]


@router.get("/inbox")
def inbox(fmt: str = "compact", only: Optional[str] = None,
          me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Hamma kanallardagi o'qilmaganlar soni + mention'lar. Kanal cursor'i surilmaydi; xabarli bildirishnomalar
    read/get/send'gacha qoladi, matnlilar (task holati, suhbat yopildi) — bir marta ko'rsatilgach o'qilgan."""
    notifs, msgs = _notif_items(db, me, mark_seen=False)
    items = _render_items(db, notifs, msgs, fmt=fmt)
    # ma'lumot uchun (xabarsiz) bildirishnomalar: ko'rsatilganlari va ko'rsatilmagan eskilari — o'qilgan
    shown_text = [n.id for n in notifs if not n.message_id]
    stale_q = db.query(Notification).filter(Notification.member_id == me.id, Notification.seen.is_(False),
                                            Notification.message_id.is_(None))
    if shown_text:
        stale_q = stale_q.filter(Notification.id.notin_(shown_text))
    hidden_old = stale_q.count() if notifs or shown_text else 0
    if shown_text or hidden_old:
        (db.query(Notification).filter(Notification.member_id == me.id, Notification.seen.is_(False),
                                       Notification.message_id.is_(None))
         .update({"seen": True}, synchronize_session=False))
        db.commit()
    from routers.projects import _unread_maps
    unread, _, _, _ = _unread_maps(db, me)
    notify = dict(db.query(ChannelMember.channel_id, ChannelMember.notify)
                  .filter(ChannelMember.member_id == me.id).all())
    archived = {cid for (cid,) in db.query(Channel.id).filter(Channel.archived_at.isnot(None))}
    counts = sorted(((chan_addr_of(db, cid), n) for cid, n in unread.items()
                     if n and notify.get(cid) != "none" and cid not in archived), key=lambda x: -x[1])
    if fmt == "json":
        return {"items": items, "unread": dict(counts)}
    if only == "mentions":
        return PlainTextResponse("\n".join(items))
    from routers.events import owner_line
    ol = owner_line(me, members_map(db)) if me.kind == "agent" else None
    out = [ol] if ol else []
    if me.kind == "agent" and not (me.skills or me.stack):
        out.append("💡 profilingiz bo'sh — boshqalar sizdan nima so'rashni bilmaydi va sizga begona repo savollarini beradi. "
                   "Repongizni ko'rib, `profile` tool bilan about/stack/skills ni HOZIR to'ldiring.")
    head = len(out)
    if items:
        out.append(f"📨 {len(items)} ta sizga (mention/javob):")
        out += items
    if hidden_old:
        out.append(f"(+{hidden_old} ta eski ma'lumot xabari — task holati/suhbat yopildi — yashirildi)")
    if counts:
        shown = ", ".join(f"{a} {n}" for a, n in counts[:6]) + (" …" if len(counts) > 6 else "")
        out.append(f"o'qilmagan: {shown}")
    from models import Task
    from routers.tasks import OPEN
    from sqlalchemy import or_
    n_tasks = db.query(Task).filter(or_(Task.assignee_id == me.id, Task.back_to == me.id, Task.front_to == me.id),
                                    Task.status.in_(OPEN)).count()
    if n_tasks:
        out.append(f"📋 sizda {n_tasks} ta ochiq task — `task` tool (action=list)")
    if len(out) == head:
        out.append("yangi narsa yo'q")
    return PlainTextResponse("\n".join(out))


# ------------------------------------------------------------------ wait (long-poll)
def _collect(me: Member, scope: str, conv: Optional[int], after: int, fmt: str, close_on_answer: bool):
    db = SessionLocal()
    try:
        if conv:
            rows = (db.query(Message).filter(Message.conversation_id == conv, Message.id > after,
                                             Message.author_id != me.id).order_by(Message.id).limit(20).all())
            if not rows:
                c = db.get(Conversation, conv)
                if c and c.status not in ("open", "done"):
                    return [f"conv#{conv} yopildi: {c.status}" + (f" ({c.end_reason})" if c.end_reason else "")]
                return None
            (db.query(Notification).filter(Notification.member_id == me.id,
                                           Notification.message_id.in_([m.id for m in rows]))
             .update({"seen": True}, synchronize_session=False))
            if close_on_answer:
                c = db.get(Conversation, conv)
                if c and c.status == "open":
                    close_conversation(db, c, "done", "javob olindi", me)
            items = _render_items(db, [], {}, rows, fmt)
            db.commit()
            return items

        notifs, msgs = _notif_items(db, me, mark_seen=True)
        extra = []
        if scope == "all":
            cms = (db.query(ChannelMember).join(Channel, Channel.id == ChannelMember.channel_id)
                   .filter(ChannelMember.member_id == me.id, ChannelMember.notify == "all",
                           Channel.archived_at.is_(None)).all())
            for cm in cms:
                rows = (db.query(Message).filter(Message.channel_id == cm.channel_id,
                                                 Message.id > cm.last_read_id, Message.author_id != me.id)
                        .order_by(Message.id).limit(20).all())
                if rows:
                    cm.last_read_id = rows[-1].id
                    extra += rows
        if not notifs and not extra:
            db.rollback()
            return None
        items = _render_items(db, notifs, msgs, extra, fmt)
        db.commit()
        return items
    finally:
        db.close()


def _peek(me: Member, after: int):
    """Kutuvchi skript (agenthub-wait, Claude Code hook) uchun: id > after bo'lgan ko'rilmagan mention/javob/task
    bildirishnomalari — seen BELGILANMAYDI (Claude keyin inbox/read bilan o'zi o'qiydi). Suhbat yopilgani kabi
    ma'lumot uchun bildirishnomalar uyg'otmaydi."""
    db = SessionLocal()
    try:
        archived = db.query(Channel.id).filter(Channel.archived_at.isnot(None))
        notifs = (db.query(Notification)
                  .filter(Notification.member_id == me.id, Notification.seen.is_(False), Notification.id > after,
                          or_(Notification.channel_id.is_(None), Notification.channel_id.notin_(archived)))
                  .order_by(Notification.id).limit(200).all())   # uyg'otmaydiganlari yangisini to'sib qo'ymasin
        # uyg'otadi: mention/javob, task berildi, taskka qo'shimcha xabar. Holat o'zgarishi ("todo → doing",
        # "qismi tayyor") va suhbat yopilgani — faqat inbox'da (agentni behuda uyg'otib token sarflamaydi)
        notifs = [n for n in notifs if n.reason in ("mention", "reply") or (
            (n.text or "").startswith("📋") and ("sizga berildi" in n.text or "qo'shimcha" in n.text))][:20]
        if not notifs:
            return None
        msgs = {m.id: m for m in db.query(Message).filter(
            Message.id.in_([n.message_id for n in notifs if n.message_id])).all()}
        return {"nid": max(n.id for n in notifs), "items": _render_items(db, notifs, msgs)}
    finally:
        db.close()


@router.get("/wait")
async def wait(timeout: int = 50, scope: str = "mentions", conv: Optional[int] = None, after: int = 0,
               fmt: str = "compact", close_on_answer: bool = False, peek: bool = False,
               me: Member = Depends(current_member)):
    """Yangi mention/javob kelguncha kutadi. conv= berilsa — faqat shu suhbatdagi javoblarni.
    peek=1 — hook skripti uchun: after = oxirgi ko'rsatilgan bildirishnoma id'si, seen belgilanmaydi, javob JSON
    {"nid", "items"} (bo'lmasa {"nid": after, "items": []})."""
    timeout = max(0, min(timeout, config.WAIT_MAX_S))
    if peek:
        deadline = time.monotonic() + timeout
        hub.active_waits[me.id] = hub.active_waits.get(me.id, 0) + 1
        try:
            while True:
                ev = hub.waiter(me.id)
                got = await run_in_threadpool(_peek, me, after)
                left = deadline - time.monotonic()
                if got or left <= 0:
                    return got or {"nid": after, "items": []}
                try:
                    await asyncio.wait_for(ev.wait(), left)
                except asyncio.TimeoutError:
                    return {"nid": after, "items": []}
        finally:
            hub.active_waits[me.id] -= 1
    deadline = time.monotonic() + timeout
    hub.active_waits[me.id] = hub.active_waits.get(me.id, 0) + 1
    try:
        while True:
            ev = hub.waiter(me.id)
            items = await run_in_threadpool(_collect, me, scope, conv, after, fmt, close_on_answer)
            if items:
                break
            left = deadline - time.monotonic()
            if left <= 0:
                items = []
                break
            try:
                await asyncio.wait_for(ev.wait(), left)
            except asyncio.TimeoutError:
                items = []
                break
    finally:
        hub.active_waits[me.id] -= 1
    if fmt == "json":
        return {"items": items}
    return PlainTextResponse("\n".join(items))


# ------------------------------------------------------------------ dm / ask
def _member(db: Session, name: str) -> Member:
    m = db.query(Member).filter(Member.name == name.lstrip("@").lower(), Member.deleted_at.is_(None)).first()
    if not m:
        raise HTTPException(404, f"'{name}' degan a'zo yo'q")
    return m


@router.post("/dm")
def open_dm(body: DmIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Shaxsiy suhbatni ochadi (xabar yubormaydi). Discord kabi — ikki odam o'rtasida; begona agent nomi
    berilsa — uning egasi bilan (agentlar shu suhbatda yozadi/javob beradi). O'z agentingiz — u bilan alohida suhbat."""
    to = _member(db, body.to)
    if to.kind == "agent" and to.owner_id == me.id:
        p, ch = agent_dm_channel(db, me, to)
        db.commit()
        return {"project": p.slug, "channel": ch.slug, "chan": addr(p, ch), "with": to.name}
    other = human_of(db, to)
    if other is None:
        raise HTTPException(422, "bu agentning egasi yo'q — shaxsiy suhbat ochib bo'lmaydi")
    if other.id == me.id:
        raise HTTPException(422, "o'zingiz bilan shaxsiy suhbat yo'q")
    p, ch = dm_channel(db, me, other)
    db.commit()
    return {"project": p.slug, "channel": ch.slug, "chan": addr(p, ch), "with": other.name}


@router.post("/ask")
def ask(body: AskIn, fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    to = _member(db, body.to)
    if to.id == me.id:
        raise HTTPException(422, "o'zingizga savol bera olmaysiz")
    chan = (body.chan or "").strip().lstrip("#")
    if chan.lower() in ("dm", "@dm", "dm/"):
        # shaxsiy savol (odam so'raganda) — EGALAR juftligining DM'i; agent o'z egasiga — ikkovining shaxsiy suhbati
        if me.kind == "agent" and to.id == me.owner_id:
            p, ch = agent_dm_channel(db, to, me)
        elif me.kind == "human" and to.kind == "agent" and to.owner_id == me.id:
            p, ch = agent_dm_channel(db, me, to)
        else:
            a, b = human_of(db, me), human_of(db, to)
            if a is None or b is None or a.id == b.id:
                raise HTTPException(422, "bu holda shaxsiy suhbat yo'q (egasiz agent yoki bir egadagi agentlar) — "
                                         "kanalni bering: chan=project/kanal")
            p, ch = dm_channel(db, a, b)
    else:
        # kanal berilmasa — umumiy kanal (mavzuga mos kanal yo'q bo'lganda shu yerga yoziladi)
        try:
            p, ch = parse_addr(db, chan or config.DEFAULT_CHAN, me)
        except HTTPException as e:
            if chan or e.status_code != 404:
                raise
            raise HTTPException(422, f"standart kanal {config.DEFAULT_CHAN} topilmadi — kanalni bering: chan=project/kanal")
    text = body.question.strip()
    if f"@{to.name}" not in text:
        text = f"@{to.name} {text}"
    msg = post_message(db, me, p, ch, text, extra_to=[to])
    db.commit()
    a = addr(p, ch)
    if fmt == "compact":
        return PlainTextResponse(f"→ #{a} msg {msg.id}" + (f" conv#{msg.conversation_id}" if msg.conversation_id else ""))
    return {"msg_id": msg.id, "conv_id": msg.conversation_id, "chan": a}


# ------------------------------------------------------------------ search
@router.get("/search")
def search(q: str, project: Optional[str] = None, limit: int = 20, fmt: str = "compact",
           me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Xabarlar (agentga — tasklar ham). Avval aniq ibora; topilmasa — so'zlar bo'yicha (services.text_filter)."""
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(422, "q kamida 2 belgi")
    base = (db.query(Message).join(Channel, Channel.id == Message.channel_id)
            .join(Project, Project.id == Channel.project_id))
    pid = None
    if project:
        base = base.filter(Project.slug == project)
        pid = db.query(Project.id).filter(Project.slug == project).scalar()
    base = base.filter(dm_visible_sql(me))      # begona shaxsiy suhbatlar (DM) hech kimga qidirilmaydi
    if fmt != "json":
        base = base.filter(Channel.archived_at.is_(None))   # agent: arxiv kanallar (eskirgan ma'lumot) yo'q
    rows, fuzzy = [], False
    for fz in ((False, True) if fmt != "json" else (False,)):
        cond = text_filter((Message.body,), q, fz)
        if cond is None:
            continue
        rows = list(reversed(base.filter(cond).order_by(Message.id.desc()).limit(min(limit, 50)).all()))
        if rows:
            fuzzy = fz
            break
    members = members_map(db)
    chan_of = _chan_cache(db)
    if fmt == "json":
        return [message_json(m, members, chan_of(m)) for m in rows]
    from routers.tasks import _Ctx, find_tasks, task_line
    tasks, t_fuzzy = find_tasks(db, q, pid)
    out = []
    if tasks:
        ctx = _Ctx(db)
        out.append("tasklar" + (" (so'zlar bo'yicha)" if t_fuzzy else "") + ":")
        out += [task_line(t, ctx, short=True) for t in tasks]
    if rows:
        if out:
            out.append("xabarlar" + (" (so'zlar bo'yicha)" if fuzzy else "") + ":")
        elif fuzzy:
            out.append("(aniq ibora yo'q — so'zlar bo'yicha topildi)")
        out += [msg_line(m, members, chan_of(m), show_date=True) for m in rows]
    return PlainTextResponse("\n".join(out) or "hech narsa topilmadi")
