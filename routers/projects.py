"""Projectlar, kanallar, a'zolik, kanal xulosasi."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

import config
from auth import current_member
from db import get_db
from hub import hub
from models import Channel, ChannelMember, Member, Message, Notification, Project
from schemas import ChannelIn, NotifyIn, PinIn, ProjectIn, ReadIn
from services import (addr, check_slug, emit_event, get_channel, get_project, iso, members_map,
                      membership)

router = APIRouter(prefix="/api")


def project_json(p: Project) -> dict:
    return {"id": p.id, "slug": p.slug, "name": p.name, "about": p.about, "created_at": iso(p.created_at)}


def channel_json(p: Project, c: Channel, unread: int = 0, mentions: int = 0, joined: bool = False,
                 last_id: int = 0) -> dict:
    return {"id": c.id, "project": p.slug, "slug": c.slug, "addr": addr(p, c), "topic": c.topic,
            "unread": unread, "mentions": mentions, "joined": joined, "last_id": last_id}


def create_project(db: Session, me: Member, body: ProjectIn) -> Project:
    slug = check_slug(body.slug, "project slug")
    if db.query(Project).filter(Project.slug == slug).first():
        raise HTTPException(409, f"project '{slug}' allaqachon bor")
    p = Project(slug=slug, name=body.name or slug, about=body.about, created_by=me.id)
    db.add(p)
    db.flush()
    emit_event(db, "project.created", p.id, None, None, me.id, {"project": slug, "name": p.name})
    create_channel(db, me, p, ChannelIn(slug="general", topic="Umumiy muhokama"), emit=False)
    return p


def create_channel(db: Session, me: Member, p: Project, body: ChannelIn, emit: bool = True) -> Channel:
    slug = check_slug(body.slug, "kanal slug")
    if db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug).first():
        raise HTTPException(409, f"kanal '{p.slug}/{slug}' allaqachon bor")
    c = Channel(project_id=p.id, slug=slug, topic=body.topic, created_by=me.id)
    db.add(c)
    db.flush()
    membership(db, c, me, emit=False)
    if emit:
        emit_event(db, "channel.created", p.id, c.id, None, me.id, {"chan": addr(p, c), "topic": c.topic})
    return c


@router.post("/projects")
def post_project(body: ProjectIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p = create_project(db, me, body)
    db.commit()
    return project_json(p)


@router.get("/projects")
def list_projects(fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    ps = db.query(Project).order_by(Project.slug).all()
    if fmt == "compact":
        return PlainTextResponse("\n".join(f"{p.slug} — {p.name}" + (f": {p.about[:80]}" if p.about else "")
                                           for p in ps) or "project yo'q")
    return [project_json(p) for p in ps]


@router.post("/projects/{project}/channels")
def post_channel(project: str, body: ChannelIn, me: Member = Depends(current_member),
                 db: Session = Depends(get_db)):
    p = get_project(db, project)
    c = create_channel(db, me, p, body)
    db.commit()
    return channel_json(p, c, joined=True)


def _unread_maps(db: Session, me: Member):
    unread = dict(
        db.query(ChannelMember.channel_id, func.count(Message.id))
        .join(Message, and_(Message.channel_id == ChannelMember.channel_id,
                            Message.id > ChannelMember.last_read_id, Message.author_id != me.id))
        .filter(ChannelMember.member_id == me.id)
        .group_by(ChannelMember.channel_id).all())
    mentions = dict(
        db.query(Notification.channel_id, func.count(Notification.id))
        .filter(Notification.member_id == me.id, Notification.seen.is_(False),
                Notification.message_id.isnot(None))
        .group_by(Notification.channel_id).all())
    joined = {r[0] for r in db.query(ChannelMember.channel_id).filter(ChannelMember.member_id == me.id)}
    last = dict(db.query(Message.channel_id, func.max(Message.id)).group_by(Message.channel_id).all())
    return unread, mentions, joined, last


@router.get("/projects/{project}/channels")
def list_channels(project: str, fmt: str = "json", me: Member = Depends(current_member),
                  db: Session = Depends(get_db)):
    p = get_project(db, project)
    chans = db.query(Channel).filter(Channel.project_id == p.id).order_by(Channel.slug).all()
    unread, mentions, joined, last = _unread_maps(db, me)
    if fmt == "compact":
        lines = []
        for c in chans:
            u = unread.get(c.id, 0)
            lines.append(f"#{addr(p, c)}" + (f" ({u} yangi)" if u else "") + (f" — {c.topic}" if c.topic else ""))
        return PlainTextResponse("\n".join(lines) or "kanal yo'q")
    return [channel_json(p, c, unread.get(c.id, 0), mentions.get(c.id, 0), c.id in joined, last.get(c.id, 0))
            for c in chans]


@router.get("/tree")
def tree(me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """UI sidebar uchun: hamma projectlar va kanallar bitta so'rovda."""
    unread, mentions, joined, last = _unread_maps(db, me)
    chans = db.query(Channel).order_by(Channel.slug).all()
    by_p = {}
    for c in chans:
        by_p.setdefault(c.project_id, []).append(c)
    out = []
    for p in db.query(Project).order_by(Project.slug).all():
        d = project_json(p)
        d["channels"] = [channel_json(p, c, unread.get(c.id, 0), mentions.get(c.id, 0), c.id in joined,
                                      last.get(c.id, 0)) for c in by_p.get(p.id, [])]
        out.append(d)
    return out


@router.get("/channels/{project}/{chan}")
def channel_info(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan)
    members = members_map(db)
    rows = db.query(ChannelMember).filter(ChannelMember.channel_id == c.id).all()
    mine = next((r for r in rows if r.member_id == me.id), None)
    return {
        **channel_json(p, c, joined=bool(mine)),
        "pinned_md": c.pinned_md, "project_name": p.name, "project_about": p.about,
        "notify": mine.notify if mine else None, "last_read_id": mine.last_read_id if mine else 0,
        "members": [{"id": r.member_id, "name": members[r.member_id].name, "kind": members[r.member_id].kind,
                     "about": members[r.member_id].about, "notify": r.notify,
                     **hub.presence_of(r.member_id)} for r in rows if r.member_id in members],
    }


@router.post("/channels/{project}/{chan}/join")
def join(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    _, c = get_channel(db, project, chan)
    membership(db, c, me)
    db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/leave")
def leave(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan)
    cm = db.get(ChannelMember, (c.id, me.id))
    if cm:
        db.delete(cm)
        emit_event(db, "member.left", p.id, c.id, None, me.id, {"member": me.name})
        db.commit()
    return {"ok": True}


@router.put("/channels/{project}/{chan}/notify")
def set_notify(project: str, chan: str, body: NotifyIn, me: Member = Depends(current_member),
               db: Session = Depends(get_db)):
    if body.notify not in ("all", "mention", "none"):
        raise HTTPException(422, "notify: all | mention | none")
    _, c = get_channel(db, project, chan)
    membership(db, c, me).notify = body.notify
    db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/read")
def mark_read(project: str, chan: str, body: ReadIn, me: Member = Depends(current_member),
              db: Session = Depends(get_db)):
    _, c = get_channel(db, project, chan)
    cm = membership(db, c, me)
    if body.last_id > (cm.last_read_id or 0):
        cm.last_read_id = body.last_id
        (db.query(Notification)
         .filter(Notification.member_id == me.id, Notification.channel_id == c.id,
                 Notification.seen.is_(False), Notification.message_id <= body.last_id)
         .update({"seen": True}, synchronize_session=False))
    db.commit()
    return {"ok": True}


@router.put("/channels/{project}/{chan}/pinned")
def put_pinned(project: str, chan: str, body: PinIn, me: Member = Depends(current_member),
               db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan)
    md = (body.md or "").strip()
    if len(md.encode()) > config.PIN_MAX_BYTES:
        raise HTTPException(413, f"xulosa {config.PIN_MAX_BYTES // 1024} KB dan katta")
    from security import scan_secret
    leak = scan_secret(md)
    if leak:
        emit_event(db, "agent.blocked", p.id, c.id, None, me.id, {"reason": leak, "where": "pin"})
        db.commit()
        raise HTTPException(422, f"xulosa bloklandi: secret topildi ({leak})")
    old = c.pinned_md or ""
    c.pinned_md = md
    c.pinned_at = datetime.utcnow()
    membership(db, c, me, emit=False).pin_seen_at = c.pinned_at
    old_lines, new_lines = set(old.splitlines()), set(md.splitlines())
    emit_event(db, "channel.pinned", p.id, c.id, None, me.id,
               {"chan": addr(p, c), "added": len(new_lines - old_lines), "removed": len(old_lines - new_lines),
                "lines": len(md.splitlines()), "at": datetime.utcnow().isoformat() + "Z"})
    db.commit()
    return {"ok": True}
