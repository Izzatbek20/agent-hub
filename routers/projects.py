"""Projectlar, kanallar, a'zolik, kanal xulosasi."""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, func
from sqlalchemy.orm import Session

import config
from auth import current_member
from db import get_db
from hub import hub
from models import Channel, ChannelMember, Conversation, Event, Member, Message, Notification, Project, Task
from schemas import ArchiveIn, ChannelIn, ChannelPatch, NotifyIn, PinIn, ProjectIn, ProjectPatch, ReadIn
from services import (DM_PROJECT, addr, advance_read, can_see, check_slug, dm_pair, dm_slug, emit_event, get_channel,
                      get_project, iso, members_map, membership, purge_channels, purge_messages)

router = APIRouter(prefix="/api")


def project_json(p: Project) -> dict:
    return {"id": p.id, "slug": p.slug, "name": p.name, "about": p.about, "created_at": iso(p.created_at)}


def my_ids(db: Session, me: Member) -> set:
    """O'zi + o'z agentlari (project kim yaratgani tekshirilganda)."""
    return {me.id} | {r[0] for r in db.query(Member.id).filter(Member.owner_id == me.id)}


def can_delete_project(me: Member, p: Project, mine: set) -> bool:
    """Admin — istalganini (dm ham); boshqa odam — o'zi yoki o'z agenti yaratganini (dm emas)."""
    if me.kind != "human":
        return False
    return bool(me.is_admin) or (p.slug != "dm" and p.created_by in mine)


def channel_json(p: Project, c: Channel, unread: int = 0, mentions: int = 0, joined: bool = False,
                 last_id: int = 0) -> dict:
    return {"id": c.id, "project": p.slug, "slug": c.slug, "addr": addr(p, c), "topic": c.topic,
            "unread": unread, "mentions": mentions, "joined": joined, "last_id": last_id,
            "archived": bool(c.archived_at)}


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
            lines.append(f"#{addr(p, c)}" + (" (arxiv, faqat o'qish)" if c.archived_at else "")
                         + (f" ({u} yangi)" if u else "") + (f" — {c.topic}" if c.topic else ""))
        return PlainTextResponse("\n".join(lines) or "kanal yo'q")
    return [channel_json(p, c, unread.get(c.id, 0), mentions.get(c.id, 0), c.id in joined, last.get(c.id, 0))
            for c in chans]


def _dm_visible(me: Member, chans: list, members: dict) -> list:
    """dm projectidagi men ko'ra oladigan suhbatlar — har odam juftligi uchun bittasi (asosiysi: nomlardan
    yasalgan slug, bo'lmasa eng eskisi). Eski agent ↔ agent / agent ↔ odam kanallari shu juftlikka yopilgan,
    lekin ro'yxatda chiqmaydi. Juftliksiz eski kanallar hech kimga chiqmaydi."""
    best = {}
    for c in chans:
        pair = dm_pair(c)
        if not pair or not can_see(me, c):
            continue
        key = (pair, c.dm_agent)                  # odam ↔ o'z agenti — har agent uchun alohida
        a, b = members.get(pair[0]), members.get(pair[1])
        canon = dm_slug(a, b) if a and b and not c.dm_agent else None
        cur = best.get(key)
        if cur is None or (c.slug == canon and cur.slug != canon) or (cur.slug != canon and c.id < cur.id):
            best[key] = c
    return sorted(best.values(), key=lambda c: c.slug)


def _dm_with(me: Member, c: Channel, members: dict) -> Optional[str]:
    """Suhbatdosh (men uchun): juftlikdagi ikkinchi odam; agent uchun — egasining suhbatdoshi.
    Odam ↔ o'z agenti: egasiga — agent, agentga — egasi."""
    pair = dm_pair(c)
    if not pair:
        return None
    if c.dm_agent:
        other = members.get(c.dm_agent if me.id == c.dm_a else c.dm_a)
        return other.name if other else None
    who = me.id if me.kind == "human" else me.owner_id
    other = members.get(pair[1] if pair[0] == who else pair[0])
    return other.name if other else None


@router.get("/tree")
def tree(fmt: str = "json", project: Optional[str] = None, all_: bool = Query(False, alias="all"),
         me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """UI sidebar uchun: hamma projectlar va kanallar bitta so'rovda. fmt=compact — agentlar uchun matn:
    a'zo bo'lingan projectlar to'liq, qolganlari bitta qatorda (project= — faqat shu project, all=true — hammasi)."""
    unread, mentions, joined, last = _unread_maps(db, me)
    notify = dict(db.query(ChannelMember.channel_id, ChannelMember.notify).filter(ChannelMember.member_id == me.id).all())
    chans = db.query(Channel).order_by(Channel.slug).all()
    by_p = {}
    for c in chans:
        by_p.setdefault(c.project_id, []).append(c)
    if fmt == "compact":
        # agent uchun: arxiv kanallar va begona DM'lar ko'rsatilmaydi (nofaol/keraksiz)
        lines, hidden, other = [], 0, []
        members = members_map(db)
        projs = db.query(Project).order_by(Project.slug).all()
        if project:
            projs = [p for p in projs if p.slug == project.strip().lower()]
            if not projs:
                raise HTTPException(404, f"'{project}' degan project yo'q")
        mine_p = {c.project_id for c in chans if c.id in joined}
        for p in projs:
            cs = _dm_visible(me, by_p.get(p.id, []), members) if p.slug == DM_PROJECT else by_p.get(p.id, [])
            hidden += sum(1 for c in cs if c.archived_at)
            cs = [c for c in cs if not c.archived_at]
            if not cs:
                continue
            if not (project or all_) and mine_p and p.id not in mine_p:
                other.append(f"{p.slug} ({len(cs)})")
                continue
            lines.append(p.slug + (f" — {p.about}" if p.about else ""))
            for c in cs:
                u, m = unread.get(c.id, 0), mentions.get(c.id, 0)
                bits = (["a'zo"] if c.id in joined else []) + ([f"{u} yangi"] if u else []) + ([f"@{m}"] if m else [])
                topic = (("shaxsiy: egangiz bilan (faqat siz ikkovingiz; bu yerdagi xabar sizga)" if c.dm_agent
                          else f"shaxsiy: egangiz ↔ {_dm_with(me, c, members)}")
                         if dm_pair(c) and me.kind == "agent" else c.topic)
                lines.append(f"  #{addr(p, c)}" + (f" [{', '.join(bits)}]" if bits else "")
                             + (f" — {topic}" if topic else ""))
        if other:
            lines.append(f"a'zo bo'lmagan projectlar: {', '.join(other)} — kanallari: channels project=<nom>")
        if hidden:
            lines.append(f"(+{hidden} arxivlangan kanal — read bilan o'qish mumkin)")
        return PlainTextResponse("\n".join(lines) or "kanal yo'q")
    out, mine, members = [], my_ids(db, me), members_map(db)
    for p in db.query(Project).order_by(Project.slug).all():
        d = project_json(p)
        d["can_delete"] = can_delete_project(me, p, mine)
        # shaxsiy suhbatlar (dm): faqat men ishtirok etganlari, juftlik bo'yicha bittadan; dm_with — suhbatdosh
        cs = _dm_visible(me, by_p.get(p.id, []), members) if p.slug == DM_PROJECT else by_p.get(p.id, [])
        d["channels"] = [{**channel_json(p, c, unread.get(c.id, 0), mentions.get(c.id, 0), c.id in joined,
                                         last.get(c.id, 0)), "notify": notify.get(c.id),
                          **({"dm_with": _dm_with(me, c, members)} if dm_pair(c) else {})} for c in cs]
        out.append(d)
    return out


@router.get("/channels/{project}/{chan}")
def channel_info(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan, me)
    members = members_map(db)
    rows = db.query(ChannelMember).filter(ChannelMember.channel_id == c.id).all()
    mine = next((r for r in rows if r.member_id == me.id), None)
    return {
        **channel_json(p, c, joined=bool(mine)),
        "pinned_md": c.pinned_md, "project_name": p.name, "project_about": p.about,
        "notify": mine.notify if mine else None, "last_read_id": mine.last_read_id if mine else 0,
        "members": [{"id": r.member_id, "name": members[r.member_id].name, "kind": members[r.member_id].kind,
                     "display_name": members[r.member_id].display_name, "about": members[r.member_id].about, "notify": r.notify,
                     **hub.presence_of(r.member_id)} for r in rows if r.member_id in members],
    }


@router.post("/channels/{project}/{chan}/join")
def join(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    _, c = get_channel(db, project, chan, me)
    membership(db, c, me)
    db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/leave")
def leave(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan, me)
    cm = db.get(ChannelMember, (c.id, me.id))
    if cm:
        db.delete(cm)
        emit_event(db, "member.left", p.id, c.id, None, me.id, {"member": me.name})
        db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/members/{name}/remove")
def remove_member(project: str, chan: str, name: str, me: Member = Depends(current_member),
                  db: Session = Depends(get_db)):
    """Odam istalgan a'zoni kanaldan chiqaradi (o'zini ham). Eslatma: kimnidir @mention qilsangiz, u qayta qo'shiladi."""
    p, c = get_channel(db, project, chan, me)
    m = db.query(Member).filter(Member.name == name.lstrip("@").lower(), Member.deleted_at.is_(None)).first()
    if not m:
        raise HTTPException(404, f"'{name}' degan a'zo yo'q")
    if me.kind != "human" and m.id != me.id:
        raise HTTPException(403, "agent faqat o'zini kanaldan chiqara oladi")
    cm = db.get(ChannelMember, (c.id, m.id))
    if cm:
        db.delete(cm)
        (db.query(Notification).filter(Notification.member_id == m.id, Notification.channel_id == c.id,
                                       Notification.seen.is_(False))
         .update({"seen": True}, synchronize_session=False))
        if m.id == me.id:
            emit_event(db, "member.left", p.id, c.id, None, me.id, {"member": me.name})
        else:
            emit_event(db, "member.removed", p.id, c.id, None, me.id, {"member": m.name, "kind": m.kind})
        db.commit()
    return {"ok": True}


@router.get("/channels/{project}/{chan}/reads")
def channel_reads(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """"Kim ko'rdi": a'zolarning o'qish kursorlari (+ agent bildirishnomani inbox/get'da ko'rgan xabarlar — `extra`).
    hide_reads yoqqanlar va o'chirilganlar ro'yxatda yo'q. Xabar bo'yicha hisob klientda: last_id >= msg.id."""
    _, c = get_channel(db, project, chan, me)
    members = members_map(db)
    out, cur = [], {}
    for cm in db.query(ChannelMember).filter(ChannelMember.channel_id == c.id):
        m = members.get(cm.member_id)
        if not m or m.deleted_at or m.hide_reads:
            continue
        cur[m.id] = cm.last_read_id or 0
        out.append({"name": m.name, "kind": m.kind, "last_id": cur[m.id], "at": iso(cm.last_read_at)})
    extra = {}
    for mid, msg_id in (db.query(Notification.member_id, Notification.message_id)
                        .filter(Notification.channel_id == c.id, Notification.seen.is_(True),
                                Notification.message_id.isnot(None))
                        .order_by(Notification.id.desc()).limit(500)):
        if mid in cur and msg_id > cur[mid]:
            extra.setdefault(members[mid].name, []).append(msg_id)
    return {"channel_id": c.id, "members": out, "extra": extra}


@router.put("/channels/{project}/{chan}/notify")
def set_notify(project: str, chan: str, body: NotifyIn, me: Member = Depends(current_member),
               db: Session = Depends(get_db)):
    if body.notify not in ("all", "mention", "none"):
        raise HTTPException(422, "notify: all | mention | none")
    _, c = get_channel(db, project, chan, me)
    membership(db, c, me).notify = body.notify
    db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/read")
def mark_read(project: str, chan: str, body: ReadIn, me: Member = Depends(current_member),
              db: Session = Depends(get_db)):
    _, c = get_channel(db, project, chan, me)
    cm = membership(db, c, me)
    if advance_read(db, cm, body.last_id, me):
        (db.query(Notification)
         .filter(Notification.member_id == me.id, Notification.channel_id == c.id,
                 Notification.seen.is_(False), Notification.message_id <= body.last_id)
         .update({"seen": True}, synchronize_session=False))
    db.commit()
    return {"ok": True}


@router.put("/channels/{project}/{chan}/pinned")
def put_pinned(project: str, chan: str, body: PinIn, me: Member = Depends(current_member),
               db: Session = Depends(get_db)):
    p, c = get_channel(db, project, chan, me)
    if c.archived_at:
        raise HTTPException(423, f"#{addr(p, c)} arxivlangan — xulosani o'zgartirib bo'lmaydi")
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


# ------------------------------------------------------------------ boshqarish: nomlash, tozalash, o'chirish
def _human(me: Member):
    if me.kind != "human":
        raise HTTPException(403, "kanal/projectni faqat odamlar boshqaradi")


@router.patch("/channels/{project}/{chan}")
def patch_channel(project: str, chan: str, body: ChannelPatch, me: Member = Depends(current_member),
                  db: Session = Depends(get_db)):
    _human(me)
    p, c = get_channel(db, project, chan, me)
    old = addr(p, c)
    if body.slug is not None:
        slug = check_slug(body.slug, "kanal slug")
        if slug != c.slug:
            if db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == slug).first():
                raise HTTPException(409, f"kanal '{p.slug}/{slug}' allaqachon bor")
            c.slug = slug
    if body.topic is not None:
        c.topic = body.topic.strip() or None
    emit_event(db, "channel.updated", p.id, c.id, None, me.id, {"chan": addr(p, c), "old": old, "topic": c.topic})
    db.commit()
    return channel_json(p, c, joined=bool(db.get(ChannelMember, (c.id, me.id))))


@router.post("/channels/{project}/{chan}/clear")
def clear_channel(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Kanaldagi barcha xabarlarni o'chiradi (kanal, a'zolar va xulosa qoladi)."""
    _human(me)
    p, c = get_channel(db, project, chan, me)
    n = purge_messages(db, [c.id])
    db.query(Conversation).filter(Conversation.channel_id == c.id).delete(synchronize_session=False)
    db.query(ChannelMember).filter(ChannelMember.channel_id == c.id).update({"last_read_id": 0}, synchronize_session=False)
    # eski suhbat/xabar hodisalari ham kanal ichida ko'rinmasin
    db.query(Event).filter(Event.channel_id == c.id, Event.type.like("conv.%")).delete(synchronize_session=False)
    emit_event(db, "channel.cleared", p.id, c.id, None, me.id, {"chan": addr(p, c), "count": n})
    hub.queue(db, {"t": "channel_clear", "channel_id": c.id})
    db.commit()
    return {"ok": True, "deleted": n}


@router.delete("/channels/{project}/{chan}")
def delete_channel(project: str, chan: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    _human(me)
    p, c = get_channel(db, project, chan, me)
    a = addr(p, c)
    purge_channels(db, [c.id])
    emit_event(db, "channel.deleted", p.id, None, None, me.id, {"chan": a})
    db.commit()
    return {"ok": True}


@router.patch("/projects/{project}")
def patch_project(project: str, body: ProjectPatch, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    _human(me)
    p = get_project(db, project)
    old = p.slug
    if body.slug is not None:
        slug = check_slug(body.slug, "project slug")
        if slug != p.slug:
            if p.slug == "dm":
                raise HTTPException(422, "'dm' projectining slug'ini o'zgartirib bo'lmaydi (ask() shuni ishlatadi)")
            if db.query(Project).filter(Project.slug == slug).first():
                raise HTTPException(409, f"project '{slug}' allaqachon bor")
            p.slug = slug
    if body.name is not None:
        p.name = body.name.strip() or p.slug
    if body.about is not None:
        p.about = body.about.strip() or None
    emit_event(db, "project.updated", p.id, None, None, me.id, {"project": p.slug, "old": old, "name": p.name})
    db.commit()
    return project_json(p)


@router.delete("/projects/{project}")
def delete_project(project: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    _human(me)
    p = get_project(db, project)
    if not can_delete_project(me, p, my_ids(db, me)):   # dm — faqat admin (ask() kerak bo'lsa qayta yaratadi)
        raise HTTPException(403, "projectni faqat uni yaratgan odam yoki admin o'chira oladi")
    ids = [r[0] for r in db.query(Channel.id).filter(Channel.project_id == p.id)]
    purge_channels(db, ids)
    db.query(Task).filter(Task.project_id == p.id).delete(synchronize_session=False)
    db.query(Event).filter(Event.project_id == p.id).delete(synchronize_session=False)
    slug, name = p.slug, p.name
    db.delete(p)
    emit_event(db, "project.deleted", None, None, None, me.id, {"project": slug, "name": name})
    db.commit()
    return {"ok": True}


@router.post("/channels/{project}/{chan}/archive")
def archive_channel(project: str, chan: str, body: ArchiveIn, me: Member = Depends(current_member),
                    db: Session = Depends(get_db)):
    """Arxivlash: xabarlar saqlanadi, lekin yozib bo'lmaydi; sidebar'da "Arxiv" ostiga tushadi."""
    _human(me)
    p, c = get_channel(db, project, chan, me)
    if bool(c.archived_at) != body.archived:
        c.archived_at = datetime.utcnow() if body.archived else None
        emit_event(db, "channel.archived" if body.archived else "channel.unarchived", p.id, c.id, None, me.id,
                   {"chan": addr(p, c)})
        db.commit()
    return channel_json(p, c, joined=bool(db.get(ChannelMember, (c.id, me.id))))
