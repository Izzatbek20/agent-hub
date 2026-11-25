"""Xabarlar: send / read / get / inbox / wait / ask / search."""
import asyncio
import hashlib
import time
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

import config
from auth import current_member
from compact import msg_line, msg_lines
from db import SessionLocal, get_db
from hub import hub
from models import Channel, ChannelMember, Conversation, Member, Message, Notification, Project
from schemas import AskIn, ChannelIn, MessageIn, ProjectIn
from services import (addr, chan_addr_of, close_conversation, get_channel, members_map, membership,
                      message_json, parse_addr, post_message)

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
    p, c = get_channel(db, project, chan)
    msg = post_message(db, me, p, c, body.body, reply_to=body.reply_to, close=body.close)
    db.commit()
    if fmt == "compact":
        extra = f" conv#{msg.conversation_id}" if msg.conversation_id else ""
        return PlainTextResponse(f"ok {msg.id} #{addr(p, c)}{extra}" + (f" hop={msg.hop}" if msg.hop else ""))
    return message_json(msg, members_map(db), addr(p, c))


# ------------------------------------------------------------------ read
@router.get("/channels/{project}/{chan}/messages")
def read(project: str, chan: str, since: Optional[int] = None, before: Optional[int] = None,
         limit: Optional[int] = None, fmt: str = "json",
         me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan)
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
        if top > (cm.last_read_id or 0):
            cm.last_read_id = top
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
def get_message(msg_id: int, offset: int = 0, limit: int = config.GET_LIMIT, fmt: str = "compact",
                me: Member = Depends(current_member), db: Session = Depends(get_db)):
    m = db.get(Message, msg_id)
    if not m:
        raise HTTPException(404, f"xabar {msg_id} topilmadi")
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
    out = head + "\n" + m.body[offset:end]
    if end < total:
        out += f"\n[davomi: get {m.id} offset={end}]"
    return PlainTextResponse(out)


# ------------------------------------------------------------------ inbox
def _notif_items(db: Session, me: Member, mark_seen: bool, limit: int = 20, after_nid: int = 0):
    notifs = (db.query(Notification)
              .filter(Notification.member_id == me.id, Notification.seen.is_(False), Notification.id > after_nid)
              .order_by(Notification.id).limit(limit).all())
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
    """Hamma kanallardagi o'qilmaganlar soni + mention'lar. Cursor surilmaydi."""
    notifs, msgs = _notif_items(db, me, mark_seen=False)
    items = _render_items(db, notifs, msgs, fmt=fmt)
    from routers.projects import _unread_maps
    unread, _, _, _ = _unread_maps(db, me)
    notify = dict(db.query(ChannelMember.channel_id, ChannelMember.notify)
                  .filter(ChannelMember.member_id == me.id).all())
    counts = sorted(((chan_addr_of(db, cid), n) for cid, n in unread.items()
                     if n and notify.get(cid) != "none"), key=lambda x: -x[1])
    if fmt == "json":
        return {"items": items, "unread": dict(counts)}
    if only == "mentions":
        return PlainTextResponse("\n".join(items))
    out = []
    if items:
        out.append(f"📨 {len(items)} ta sizga (mention/javob):")
        out += items
    if counts:
        shown = ", ".join(f"{a} {n}" for a, n in counts[:6]) + (" …" if len(counts) > 6 else "")
        out.append(f"o'qilmagan: {shown}")
    return PlainTextResponse("\n".join(out) or "yangi narsa yo'q")


# ------------------------------------------------------------------ wait (long-poll)
def _collect(me: Member, scope: str, conv: Optional[int], after: int, fmt: str, close_on_answer: bool,
             peek: bool = False):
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

        if peek:   # responder daemon: o'qilgan deb belgilamaydi, faqat nid > after
            notifs, msgs = _notif_items(db, me, mark_seen=False, after_nid=after)
            return _render_items(db, notifs, msgs, (), fmt) if notifs else None
        notifs, msgs = _notif_items(db, me, mark_seen=True)
        extra = []
        if scope == "all":
            cms = (db.query(ChannelMember).filter(ChannelMember.member_id == me.id,
                                                   ChannelMember.notify == "all").all())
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


@router.get("/wait")
async def wait(timeout: int = 50, scope: str = "mentions", conv: Optional[int] = None, after: int = 0,
               fmt: str = "compact", close_on_answer: bool = False, peek: bool = False,
               me: Member = Depends(current_member)):
    """Yangi mention/javob kelguncha kutadi. conv= berilsa — faqat shu suhbatdagi javoblarni.
    peek=1: o'qilgan deb belgilamaydi, after = oxirgi ko'rilgan notification id (daemon uchun)."""
    timeout = max(0, min(timeout, config.WAIT_MAX_S))
    deadline = time.monotonic() + timeout
    hub.active_waits[me.id] = hub.active_waits.get(me.id, 0) + 1
    try:
        while True:
            ev = hub.waiter(me.id)
            items = await run_in_threadpool(_collect, me, scope, conv, after, fmt, close_on_answer, peek)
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


# ------------------------------------------------------------------ ask
def _dm_channel(db: Session, me: Member, other: Member) -> Channel:
    p = db.query(Project).filter(Project.slug == "dm").first()
    if not p:
        from routers.projects import create_project
        p = create_project(db, me, ProjectIn(slug="dm", name="Shaxsiy savollar", about="ask() uchun 1:1 kanallar"))
    a, b = sorted([me.name, other.name])
    slug = f"{a}--{b}"
    if len(slug) > 64:
        slug = f"{a[:24]}--{b[:24]}-{hashlib.sha1(slug.encode()).hexdigest()[:8]}"
    ch = db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug).first()
    if not ch:
        from routers.projects import create_channel
        ch = create_channel(db, me, p, ChannelIn(slug=slug, topic=f"{a} ↔ {b}"))
    return p, ch


@router.post("/ask")
def ask(body: AskIn, fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    to = db.query(Member).filter(Member.name == body.to.lstrip("@").lower()).first()
    if not to:
        raise HTTPException(404, f"'{body.to}' degan a'zo yo'q")
    if to.id == me.id:
        raise HTTPException(422, "o'zingizga savol bera olmaysiz")
    if body.chan:
        p, ch = parse_addr(db, body.chan)
    else:
        p, ch = _dm_channel(db, me, to)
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
    q = q.strip()
    if len(q) < 2:
        raise HTTPException(422, "q kamida 2 belgi")
    like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
    qry = db.query(Message).filter(Message.body.like(like, escape="\\"))
    if project:
        qry = qry.join(Channel, Channel.id == Message.channel_id).join(Project, Project.id == Channel.project_id) \
                 .filter(Project.slug == project)
    rows = list(reversed(qry.order_by(Message.id.desc()).limit(min(limit, 50)).all()))
    members = members_map(db)
    chan_of = _chan_cache(db)
    if fmt == "json":
        return [message_json(m, members, chan_of(m)) for m in rows]
    return PlainTextResponse("\n".join(msg_line(m, members, chan_of(m), show_date=True) for m in rows)
                             or "hech narsa topilmadi")
