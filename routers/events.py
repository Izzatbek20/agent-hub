"""Hodisalar, suhbatlar, presence, a'zolar."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from auth import (check_password_strength, current_member, generate_password, hash_password, hash_token,
                  new_token, require_human)
from db import get_db
from hub import hub
from models import Channel, Conversation, Event, Member, Project
from schemas import AgentIn, CloseIn, HumanIn, PresenceIn
from services import (chan_addr_of, check_slug, close_conversation, conv_json, emit_event, event_json, iso,
                      members_map)

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ events
@router.get("/events")
def events(project: Optional[str] = None, channel_id: Optional[int] = None, since: int = 0,
           before: Optional[int] = None, limit: int = 100,
           me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Hodisalar lentasi — faqat odamlar uchun (agentlarga hech qachon berilmaydi)."""
    q = db.query(Event)
    if project:
        p = db.query(Project).filter(Project.slug == project).first()
        if not p:
            raise HTTPException(404, "project topilmadi")
        q = q.filter(Event.project_id == p.id)
    if channel_id:
        q = q.filter(Event.channel_id == channel_id)
    if since:
        rows = q.filter(Event.id > since).order_by(Event.id).limit(min(limit, 500)).all()
    else:
        if before:
            q = q.filter(Event.id < before)
        rows = list(reversed(q.order_by(Event.id.desc()).limit(min(limit, 500)).all()))
    members = members_map(db)
    return [event_json(e, members) for e in rows]


# ------------------------------------------------------------------ conversations
@router.get("/conversations")
def conversations(status: Optional[str] = "open", channel_id: Optional[int] = None, limit: int = 50,
                  me: Member = Depends(current_member), db: Session = Depends(get_db)):
    q = db.query(Conversation)
    if status and status != "all":
        q = q.filter(Conversation.status == status)
    if channel_id:
        q = q.filter(Conversation.channel_id == channel_id)
    rows = q.order_by(Conversation.id.desc()).limit(min(limit, 200)).all()
    members = members_map(db)
    return [conv_json(c, members, chan_addr_of(db, c.channel_id)) for c in rows]


@router.post("/conversations/{conv_id}/close")
def close(conv_id: int, body: CloseIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    c = db.get(Conversation, conv_id)
    if not c:
        raise HTTPException(404, "suhbat topilmadi")
    if body.status not in ("done", "failed", "needs_human"):
        raise HTTPException(422, "status: done | failed | needs_human")
    reason = body.reason or ("odam to'xtatdi" if me.kind == "human" else "yopildi")
    close_conversation(db, c, body.status, reason, me)
    db.commit()
    return conv_json(c, members_map(db), chan_addr_of(db, c.channel_id))


# ------------------------------------------------------------------ presence
_EVENTS = {"agent.session_start", "agent.session_end", "agent.working", "agent.limit", "conv.failed"}


@router.post("/presence")
def presence(body: PresenceIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    if body.state not in ("offline", "idle", "working", "answering"):
        raise HTTPException(422, "state: offline | idle | working | answering")
    hub.touch(me, body.state, body.where, force=True)
    if body.event:
        if body.event not in _EVENTS:
            raise HTTPException(422, f"event: {', '.join(sorted(_EVENTS))}")
        ch_id = proj_id = None
        if body.where and "/" in body.where:
            ps, cs = body.where.split("/", 1)
            p = db.query(Project).filter(Project.slug == ps).first()
            ch = p and db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == cs).first()
            if ch:
                ch_id, proj_id = ch.id, p.id
        owner = db.get(Member, me.owner_id) if me.owner_id else None
        emit_event(db, body.event, proj_id, ch_id, None, me.id,
                   {"where": body.where, "detail": (body.detail or "")[:200], "owner": owner.name if owner else None})
        db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ members
def member_json(m: Member, members=None) -> dict:
    owner = (members or {}).get(m.owner_id) if m.owner_id else None
    return {"id": m.id, "name": m.name, "kind": m.kind, "owner": owner.name if owner else None,
            "repo": m.repo, "about": m.about, "is_admin": m.is_admin, "has_password": bool(m.password_hash), "created_at": iso(m.created_at),
            **hub.presence_of(m.id)}


@router.get("/me")
def whoami(me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return member_json(me, members_map(db))


@router.get("/members")
def list_members(me: Member = Depends(current_member), db: Session = Depends(get_db)):
    members = members_map(db)
    return [member_json(m, members) for m in sorted(members.values(), key=lambda x: (x.kind, x.name))]


def create_member(db: Session, name: str, kind: str, owner: Optional[Member] = None, repo=None, about=None,
                  is_admin: bool = False):
    name = check_slug(name, "nom")
    if db.query(Member).filter(Member.name == name).first():
        raise HTTPException(409, f"'{name}' allaqachon bor")
    token = new_token(kind)
    m = Member(name=name, kind=kind, owner_id=owner.id if owner else None, token_hash=hash_token(token),
               repo=repo, about=about, is_admin=is_admin)
    db.add(m)
    db.flush()
    return m, token


@router.post("/agents")
def add_agent(body: AgentIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Odam o'ziga agent qo'shadi → token faqat bir marta ko'rsatiladi."""
    m, token = create_member(db, body.name, "agent", me, body.repo, body.about)
    emit_event(db, "member.created", None, None, None, me.id, {"member": m.name, "kind": "agent"})
    db.commit()
    return {**member_json(m, members_map(db)), "token": token}


@router.post("/humans")
def add_human(body: HumanIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    if not me.is_admin:
        raise HTTPException(403, "faqat admin odam qo'sha oladi")
    pw = body.password or generate_password()
    check_password_strength(pw)
    m, token = create_member(db, body.name, "human", None, None, body.about, body.is_admin)
    m.password_hash = hash_password(pw)
    emit_event(db, "member.created", None, None, None, me.id, {"member": m.name, "kind": "human"})
    db.commit()
    return {**member_json(m), "token": token, "password": pw}


@router.post("/members/{name}/rotate-token")
def rotate(name: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    m = db.query(Member).filter(Member.name == name).first()
    if not m:
        raise HTTPException(404, "topilmadi")
    if not (me.is_admin or m.id == me.id or m.owner_id == me.id):
        raise HTTPException(403, "ruxsat yo'q")
    token = new_token(m.kind)
    m.token_hash = hash_token(token)
    db.commit()
    return {"name": m.name, "token": token}
