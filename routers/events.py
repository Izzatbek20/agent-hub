"""Hodisalar, suhbatlar, a'zolar."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from auth import (set_agent_token, unseal_token, check_password_strength, current_member, generate_password, hash_password, hash_token,
                  new_token, require_human)
from db import get_db
from hub import hub
from models import Alert, AuthSession, ChannelMember, Conversation, Event, Member, Notification, Presence, Project
from schemas import AgentIn, CloseIn, HumanIn, MemberPatch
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


# ------------------------------------------------------------------ members
PROFILE_FIELDS = ("display_name", "about", "stack", "skills", "notes")


def member_json(m: Member, members=None) -> dict:
    owner = (members or {}).get(m.owner_id) if m.owner_id else None
    return {"id": m.id, "name": m.name, "display_name": m.display_name, "kind": m.kind,
            "owner": owner.name if owner else None, "about": m.about, "stack": m.stack, "skills": m.skills, "notes": m.notes,
            "is_admin": m.is_admin, "has_password": bool(m.password_hash), "created_at": iso(m.created_at),
            **hub.presence_of(m.id)}


def can_manage(me: Member, m: Member) -> bool:
    """Admin — hammani; odam — o'zini va o'z agentlarini; agent — faqat o'zini."""
    return me.is_admin or m.id == me.id or (me.kind == "human" and m.owner_id == me.id)


def _get_member(db: Session, name: str) -> Member:
    m = db.query(Member).filter(Member.name == name.lstrip("@").lower(), Member.deleted_at.is_(None)).first()
    if not m:
        raise HTTPException(404, f"'{name}' degan a'zo yo'q")
    return m


def profile_text(m: Member, members: dict) -> str:
    """Agentlar uchun (who tool): kim, nimani biladi, qanday murojaat qilish."""
    owner = members.get(m.owner_id) if m.owner_id else None
    head = f"@{m.name}" + (f" — {m.display_name}" if m.display_name else "") + f" ({m.kind}" + (f", egasi @{owner.name}" if owner else "") + (", admin" if m.is_admin else "") + ")"
    p = hub.presence_of(m.id)
    lines = [head + f" — {p['state']}"]
    for label, val in (("haqida", m.about), ("stack", m.stack)):
        if val:
            lines.append(f"{label}: {val}")
    if m.skills:
        lines.append("biladi / javob beradi:\n" + m.skills.strip())
    if m.notes:
        lines.append("murojaat qoidalari:\n" + m.notes.strip())
    if len(lines) == 1:
        lines.append("(profil to'ldirilmagan)")
    return "\n".join(lines)


def directory_line(m: Member, members: dict) -> str:
    owner = members.get(m.owner_id) if m.owner_id else None
    bits = [f"@{m.name}" + (f" ({m.display_name})" if m.display_name else "") + f" [{m.kind}" + (f", egasi @{owner.name}" if owner else "") + f", {hub.presence_of(m.id)['state']}]"]
    if m.about:
        bits.append(m.about)
    if m.stack:
        bits.append(f"stack: {m.stack}")
    if m.skills:
        first = m.skills.strip().splitlines()[0]
        bits.append(f"biladi: {first[:100]}" + ("…" if len(first) > 100 or "\n" in m.skills.strip() else ""))
    return " — ".join(bits)


@router.get("/me")
def whoami(me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return member_json(me, members_map(db))


@router.get("/members")
def list_members(fmt: str = "json", kind: Optional[str] = None,
                 me: Member = Depends(current_member), db: Session = Depends(get_db)):
    if kind == "sticker":            # MCP who kind=sticker — stikerlar ro'yxati (alohida tool shart emas)
        from routers.stickers import list_stickers
        return list_stickers(fmt=fmt, me=me, db=db)
    members = members_map(db)
    live = sorted((m for m in members.values() if not m.deleted_at and (not kind or m.kind == kind)),
                  key=lambda x: (x.kind, x.name))
    if fmt == "compact":
        return PlainTextResponse("\n".join(directory_line(m, members) for m in live) or "a'zo yo'q")
    return [member_json(m, members) for m in live]


@router.get("/members/{name}")
def get_member(name: str, fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    m = _get_member(db, name)
    members = members_map(db)
    if fmt == "compact":
        return PlainTextResponse(profile_text(m, members))
    out = {**member_json(m, members), "can_manage": can_manage(me, m)}
    if out["can_manage"] and m.seen_at:
        out["seen"] = {"ip": m.seen_ip, "host": m.seen_host, "via": m.seen_via, "at": iso(m.seen_at)}
    return out


def apply_profile(m: Member, body, only_set: bool = True):
    for f in PROFILE_FIELDS:
        v = getattr(body, f, None)
        if v is None and only_set:
            continue
        v = (v or "").strip()
        setattr(m, f, v or None)


@router.patch("/members/{name}")
def patch_member(name: str, body: MemberPatch, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Profilni tahrirlash. None — o'zgarmaydi, "" — tozalanadi."""
    m = _get_member(db, name)
    if not can_manage(me, m):
        raise HTTPException(403, "faqat o'zingizni, o'z agentlaringizni (admin — hammani) tahrirlay olasiz")
    from security import scan_secret
    for f in PROFILE_FIELDS:
        leak = scan_secret(getattr(body, f, None) or "")
        if leak:
            raise HTTPException(422, f"profil bloklandi: secret topildi ({leak})")
    apply_profile(m, body)
    if body.is_admin is not None and body.is_admin != m.is_admin:
        if not me.is_admin or m.kind != "human":
            raise HTTPException(403, "adminlikni faqat admin, faqat odamga bera oladi")
        if m.id == me.id:
            raise HTTPException(422, "o'zingizning adminligingizni olib tashlay olmaysiz")
        m.is_admin = body.is_admin
    emit_event(db, "member.updated", None, None, None, me.id, {"member": m.name, "kind": m.kind})
    db.commit()
    return member_json(m, members_map(db))


@router.delete("/members/{name}")
def delete_member(name: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Admin — istalgan a'zoni (o'zidan tashqari), odam — faqat o'z agentlarini o'chiradi.
    Soft delete: eski xabarlar muallifi bilan qoladi; token/parol/sessiya/a'zoliklar bekor qilinadi.
    Odam o'chirilsa, uning agentlari ham o'chadi."""
    m = _get_member(db, name)
    if m.id == me.id:
        raise HTTPException(422, "o'zingizni o'chira olmaysiz")
    if not (me.is_admin or (m.kind == "agent" and m.owner_id == me.id)):
        raise HTTPException(403, "faqat o'z agentlaringizni o'chira olasiz (odamlarni — admin)")
    gone = [m]
    if m.kind == "human":         # egasiz agent qolmasin: odam bilan birga uning agentlari ham o'chadi
        gone += db.query(Member).filter(Member.owner_id == m.id, Member.kind == "agent",
                                        Member.deleted_at.is_(None)).all()
    for x in gone:
        _soft_delete(db, x)
        emit_event(db, "member.deleted", None, None, None, me.id, {"member": x.name, "kind": x.kind})
    db.commit()
    return {"ok": True, "name": m.name, "agents": [x.name for x in gone[1:]]}


def _soft_delete(db: Session, m: Member):
    m.deleted_at = datetime.utcnow()
    m.token_hash = hash_token("deleted:" + new_token(m.kind))    # eski token endi ishlamaydi
    m.token_enc = None
    m.password_hash = None
    for model in (Alert, AuthSession, ChannelMember, Notification, Presence):
        db.query(model).filter(model.member_id == m.id).delete(synchronize_session=False)
    hub.presence.pop(m.id, None)


def create_member(db: Session, name: str, kind: str, owner: Optional[Member] = None, repo=None, about=None,
                  is_admin: bool = False, profile=None):
    name = check_slug(name, "nom")
    old = db.query(Member).filter(Member.name == name).first()
    if old and not old.deleted_at:
        raise HTTPException(409, f"'{name}' allaqachon bor")
    if old:                       # o'chirilgan a'zo nomini bo'shatamiz (eski xabarlarda "nom~id" ko'rinadi)
        old.name = f"{name[:50]}~{old.id}"
        db.flush()
    token = new_token(kind)
    m = Member(name=name, kind=kind, owner_id=owner.id if owner else None, token_hash=hash_token(token),
               repo=repo, about=about, is_admin=is_admin)
    set_agent_token(m, token)
    if profile is not None:
        apply_profile(m, profile)
    db.add(m)
    db.flush()
    return m, token


@router.post("/agents")
def add_agent(body: AgentIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Odam o'ziga agent qo'shadi → token faqat bir marta ko'rsatiladi."""
    m, token = create_member(db, body.name, "agent", me, profile=body)
    emit_event(db, "member.created", None, None, None, me.id, {"member": m.name, "kind": "agent"})
    db.commit()
    return {**member_json(m, members_map(db)), "token": token}


@router.post("/humans")
def add_human(body: HumanIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    if not me.is_admin:
        raise HTTPException(403, "faqat admin odam qo'sha oladi")
    pw = body.password or generate_password()
    check_password_strength(pw)
    m, token = create_member(db, body.name, "human", None, None, None, body.is_admin, profile=body)
    m.password_hash = hash_password(pw)
    emit_event(db, "member.created", None, None, None, me.id, {"member": m.name, "kind": "human"})
    db.commit()
    return {**member_json(m), "token": token, "password": pw}


@router.post("/members/{name}/rotate-token")
def rotate(name: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    m = _get_member(db, name)
    if not can_manage(me, m):
        raise HTTPException(403, "ruxsat yo'q")
    token = new_token(m.kind)
    set_agent_token(m, token)
    db.commit()
    return {"name": m.name, "token": token}


@router.get("/members/{name}/token")
def show_token(name: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Agentning joriy tokeni (egasi yoki admin). Shifrlangan nusxa yo'q bo'lsa (eski agent) — token: null."""
    m = _get_member(db, name)
    if m.kind != "agent" or not can_manage(me, m):
        raise HTTPException(403, "faqat o'z agentingiz (admin — hamma agent) tokenini ko'ra olasiz")
    return {"name": m.name, "token": unseal_token(m.token_enc)}
