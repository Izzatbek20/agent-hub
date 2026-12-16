"""Tasklar: project ichidagi vazifalar — kim yozdi (created_by), kim qiladi (assignee), holati.

Huquqlar (foydalanuvchi qarori): istalgan odam istalgan taskni o'zgartiradi/o'chiradi;
agent — o'zi yozgan yoki o'ziga biriktirilgan taskni o'zgartiradi, faqat o'zi yozganini o'chiradi.
Task yaratish va biriktirish — odam ham, agent ham (agent boshqa agentga task bera oladi).

Qismlar: bitta task ichida umumiy tavsif (body) + backend (body_back, back_to) va frontend (body_front, front_to)
qismlari; har qism alohida "tayyor" (back_done_at/front_done_at). Hamma ishlatilgan qism tayyor bo'lsa — task
avtomatik "review"ga o'tadi. Chat xabarlari taskga bog'lanadi (messages.task_id/task_part) — services.task_for_message.
"""
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from auth import current_member
from compact import flat, local, who
from db import get_db
from hub import hub
from models import Channel, Event, Member, Message, Notification, Project, Task
from schemas import TaskIn, TaskLinkIn, TaskPatch, TaskToolIn
from security import scan_secret
from services import (PARTS, acts_for, author_part, can_see, chan_addr_of, emit_event, get_project, iso, members_map,
                      message_json, norm_part, similar, task_link_note, text_filter)

router = APIRouter(prefix="/api")

STATUSES = ("todo", "doing", "review", "done", "cancelled")
OPEN = ("todo", "doing", "review")
PRIORITIES = ("low", "normal", "high")
PART_UZ = {"back": "backend", "front": "frontend"}


# ------------------------------------------------------------------ yordamchilar
def _member(db: Session, name: Optional[str]) -> Optional[Member]:
    name = (name or "").strip().lstrip("@").lower()
    if not name:
        return None
    m = db.query(Member).filter(Member.name == name, Member.deleted_at.is_(None)).first()
    if not m:
        raise HTTPException(404, f"'{name}' degan a'zo yo'q")
    return m


def _due(s: Optional[str]) -> Optional[datetime]:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d")
    except ValueError:
        raise HTTPException(422, "due (muddat) YYYY-MM-DD ko'rinishida bo'lsin")


def _channel(db: Session, p: Project, s: Optional[str]) -> Optional[Channel]:
    s = (s or "").strip().lstrip("#").lower()
    if not s:
        return None
    if "/" in s:
        proj, s = s.split("/", 1)
        if proj != p.slug:
            raise HTTPException(422, f"kanal shu projectdan ({p.slug}) bo'lsin")
    ch = db.query(Channel).filter(Channel.project_id == p.id, Channel.slug == s).first()
    if not ch:
        raise HTTPException(404, f"kanal '{p.slug}/{s}' topilmadi")
    return ch


def _check(v: Optional[str], allowed, what: str) -> str:
    if v not in allowed:
        raise HTTPException(422, f"{what}: {' | '.join(allowed)}")
    return v


# Sarlavha boshidagi "muhim" belgilari (🔴, ❗, 🔥, "JUDA ZARUR:"...) — buning uchun priority bor (foydalanuvchi talabi
# 2026-12-05): belgi olib tashlanadi, task priority=high bo'ladi.
URGENT_RX = re.compile(r"^(?:\s*(?:[🔴🟥🟠🟧❗❕‼⁉⚠🔥🚨⛔🆘📌⭐❌]\ufe0f?"
                       r"|\[\s*(?:juda\s+)?(?:zarur|muhim|shoshilinch|urgent|important|asap|critical|high)\s*!*\s*\]"
                       r"|(?:juda\s+)?(?:zarur|muhim|shoshilinch|urgent|important|asap|critical)\s*[!.:—-]+)\s*[-—:|]?)+",
                       re.I)


def clean_title(title: str):
    """(toza sarlavha, muhimmi). Belgi faqat boshida bo'lsa olinadi; sarlavha bo'shab qolsa — tegmaydi."""
    m = URGENT_RX.match(title or "")
    if not m or not m.group(0).strip():
        return title, False
    rest = title[m.end():].strip()
    return (rest, True) if rest else (title, False)


TITLE_MAX, TITLE_SHORT = 255, 120


def _text(title: Optional[str], body: Optional[str]):
    title = (title or "").strip()
    if not title:
        raise HTTPException(422, "task nomi (title) bo'sh")
    body = (body or "").strip() or None
    title = " ".join(title.split()) if len(title) > TITLE_MAX else title
    if len(title) > TITLE_MAX:          # uzun matn sarlavhaga tashlangan: qisqasi — sarlavha, to'liq matni — tavsif boshiga
        full = title
        cut = title[:TITLE_SHORT].rsplit(" ", 1)[0] or title[:TITLE_SHORT]
        title = cut.rstrip(" .,:;—-") + "…"
        if not body or full not in body:
            body = full + ("\n\n" + body if body else "")
    leak = scan_secret(title + "\n" + (body or ""))
    if leak:
        raise HTTPException(422, f"task bloklandi: secret topildi ({leak})")
    return title, body


def _part_text(v: Optional[str]) -> Optional[str]:
    v = (v or "").strip() or None
    leak = scan_secret(v or "")
    if leak:
        raise HTTPException(422, f"task bloklandi: secret topildi ({leak})")
    return v


def _parts_used(t: Task) -> List[str]:
    """Qaysi qismlar ishlatilyapti (tavsifi yoki ijrochisi bor)."""
    return [p for p in PARTS if getattr(t, f"body_{p}") or getattr(t, f"{p}_to")]


def _get(db: Session, task_id: int) -> Task:
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, deleted_note(db, task_id) or f"task#{task_id} topilmadi")
    return t


def deleted_note(db: Session, task_id: int) -> Optional[str]:
    """O'chirilgan task: kim, qachon, sarlavhasi (task.deleted hodisasidan) — agent eski raqamni ishlatsa adashmasin."""
    for e in (db.query(Event).filter(Event.type == "task.deleted").order_by(Event.id.desc()).limit(1000)):
        d = e.data or {}
        if d.get("task") == task_id:
            a = db.get(Member, e.actor_id) if e.actor_id else None
            return (f"task#{task_id} o'chirilgan ({local(e.created_at).strftime('%m-%d %H:%M')}"
                    f"{', ' + who(a) if a else ''}): {d.get('title') or ''}")
    return None


def can_edit(me: Member, t: Task) -> bool:
    """Odam — hammasini; agent — o'zi yoki egasi yozgan / ularga berilgan taskni."""
    return me.kind == "human" or bool(acts_for(me) & {t.created_by, t.assignee_id, t.back_to, t.front_to})


def can_delete(me: Member, t: Task) -> bool:
    return me.kind == "human" or t.created_by in acts_for(me)


class _Ctx:
    """Project/kanal nomlari (ro'yxat chiqarishda har task uchun so'rov qilmaslik uchun)."""

    def __init__(self, db: Session):
        db.flush()                              # autoflush o'chiq — bog'langan xabarlar soni to'g'ri bo'lsin
        self.members = members_map(db)
        self.projects = {p.id: p for p in db.query(Project).all()}
        self.channels = {c.id: c for c in db.query(Channel).all()}
        self.links = dict(db.query(Message.task_id, func.count(Message.id))
                          .filter(Message.task_id.isnot(None)).group_by(Message.task_id).all())

    def chan(self, t: Task) -> Optional[str]:
        c = self.channels.get(t.channel_id) if t.channel_id else None
        p = self.projects.get(t.project_id)
        return f"{p.slug}/{c.slug}" if c and p else None

    def ref(self, mid: Optional[int]) -> Optional[dict]:
        m = self.members.get(mid) if mid else None
        return {"name": m.name, "kind": m.kind} if m else None


def task_json(t: Task, ctx: _Ctx) -> dict:
    p = ctx.projects.get(t.project_id)
    return {
        "id": t.id, "project": p.slug if p else None, "chan": ctx.chan(t),
        "title": t.title, "body": t.body, "status": t.status, "priority": t.priority,
        "assignee": ctx.ref(t.assignee_id), "created_by": ctx.ref(t.created_by), "updated_by": ctx.ref(t.updated_by),
        "source_msg_id": t.source_msg_id, "position": _pos(t), "due": t.due_at.strftime("%Y-%m-%d") if t.due_at else None,
        "created_at": iso(t.created_at), "updated_at": iso(t.updated_at), "done_at": iso(t.done_at),
        "back": t.body_back, "front": t.body_front, "back_to": ctx.ref(t.back_to), "front_to": ctx.ref(t.front_to),
        "back_done": iso(t.back_done_at), "front_done": iso(t.front_done_at), "links": ctx.links.get(t.id, 0),
    }


def _pos(t: Task) -> float:
    return t.position if t.position is not None else t.created_at.timestamp()


def task_line(t: Task, ctx: _Ctx, short: bool = False) -> str:
    """Agentlar uchun bitta qator: #12 [doing] !high Nomi — yozdi: ali → qiladi: @front-ai · muddat 11-30 · shop/api.
    short (ro'yxat/qidiruv): muallifsiz, ijrochi faqat bo'lsa: #12 [doing] Nomi · → @front-ai · back: @api ✓ · shop/api"""
    m = ctx.members
    pr = {"high": " !high", "low": " ↓low"}.get(t.priority, "")
    by = who(m[t.created_by]) if t.created_by in m else "?"
    to = who(m[t.assignee_id]) if t.assignee_id in m else "hech kim"
    p = ctx.projects.get(t.project_id)
    where = ctx.chan(t) or (p.slug if p else "?")
    bits = [f"#{t.id} [{t.status}]{pr} {t.title}"]
    if not short:
        bits.append(f"yozdi: {by} → qiladi: {to}")
    elif t.assignee_id in m:
        bits.append(f"→ {to}")
    for part in _parts_used(t):
        pt = getattr(t, f"{part}_to")
        bits.append(f"{part}: {who(m[pt]) if pt in m else '-'}{' ✓' if getattr(t, f'{part}_done_at') else ''}")
    if ctx.links.get(t.id):
        bits.append(f"{ctx.links[t.id]} xabar")
    if t.due_at:
        bits.append(f"muddat {t.due_at.strftime('%m-%d')}")
    bits.append(where)
    return " · ".join(bits)


def task_detail(t: Task, ctx: _Ctx, db: Session) -> str:
    out = [task_line(t, ctx), f"yaratildi {local(t.created_at).strftime('%m-%d %H:%M')}"
           + (f", yangilandi {local(t.updated_at).strftime('%m-%d %H:%M')}" if t.updated_at != t.created_at else "")]
    if t.source_msg_id:
        out.append(f"manba xabar: {t.source_msg_id} (get {t.source_msg_id})")
    if t.body:
        out += ["", t.body]
    for part in PARTS:
        body, pt, done = getattr(t, f"body_{part}"), getattr(t, f"{part}_to"), getattr(t, f"{part}_done_at")
        if not (body or pt):
            continue
        head = f"## {PART_UZ[part]} ({part})"
        if pt in ctx.members:
            head += f" — qiladi: {who(ctx.members[pt])}"
        out += ["", head + (" ✓ tayyor" if done else ""), body or "(tavsif yo'q)"]
    msgs = (db.query(Message).filter(Message.task_id == t.id).order_by(Message.id.desc()).limit(25).all())[::-1]
    if msgs:
        n = ctx.links.get(t.id, len(msgs))
        out += ["", f"bog'langan xabarlar ({n}{', oxirgi 25' if n > 25 else ''}; to'liq: get <id>):"]
        for x in msgs:
            a = ctx.members.get(x.author_id)
            txt = flat(x.body)
            out.append(f"{x.id} {('[' + x.task_part + '] ') if x.task_part else ''}{who(a) if a else '?'} "
                       f"{local(x.created_at).strftime('%m-%d %H:%M')}: {txt[:160]}{'…' if len(txt) > 160 else ''}")
    return "\n".join(out)


def _snap(t: Task) -> dict:
    return {"assignee": t.assignee_id, "status": t.status, "back_to": t.back_to, "front_to": t.front_to,
            "back_done": bool(t.back_done_at), "front_done": bool(t.front_done_at)}


def _notify(db: Session, t: Task, me: Member, created: bool, old: Optional[dict]) -> List[str]:
    """Kimga bildirish kerak: yangi bajaruvchiga (asosiy yoki qism); holat o'zgarsa — yozgan va bajaruvchilarga;
    qism tayyor bo'lsa — yozgan va asosiy bajaruvchiga (o'zgartirgan o'zidan tashqari).
    Agentlarga — inbox/wait bildirishnomasi; odamlar nomlari qaytariladi (hodisa data.notify → sayt/Telegram)."""
    members = members_map(db)
    old = old or {}
    rec: Dict[int, str] = {}
    title = t.title[:80]
    if t.assignee_id and t.assignee_id != me.id and (created or old.get("assignee") != t.assignee_id):
        rec[t.assignee_id] = f"📋 task#{t.id} sizga berildi ({who(me)}): {title} — task get {t.id}"
    for part in PARTS:
        pt = getattr(t, f"{part}_to")
        if pt and pt != me.id and pt not in rec and (created or old.get(f"{part}_to") != pt):
            rec[pt] = f"📋 task#{t.id} ({PART_UZ[part]} qismi) sizga berildi ({who(me)}): {title} — task get {t.id}"
    if not created and old.get("status") != t.status:
        for mid in (t.created_by, t.assignee_id, t.back_to, t.front_to):
            if mid and mid != me.id and mid not in rec:
                rec[mid] = f"📋 task#{t.id} {old.get('status')} → {t.status} ({who(me)}): {title}"
    if not created:
        for part in PARTS:
            if getattr(t, f"{part}_done_at") and not old.get(f"{part}_done"):
                for mid in (t.created_by, t.assignee_id):
                    if mid and mid != me.id and mid not in rec:
                        rec[mid] = f"📋 task#{t.id} {PART_UZ[part]} qismi tayyor ({who(me)}): {title}"
    wake, humans = [], []
    for mid, text in rec.items():
        m = members.get(mid)
        if not m or m.deleted_at:
            continue
        if m.kind == "agent":
            db.add(Notification(member_id=mid, reason="conv", text=text[:255]))
            wake.append(mid)
            # agent egasi ham bilsin (o'zi o'zgartirgan bo'lmasa)
            owner = members.get(m.owner_id) if m.owner_id else None
            if owner and not owner.deleted_at and owner.id != me.id and owner.kind == "human":
                humans.append(owner.name)
        else:
            humans.append(m.name)
    hub.queue(db, wake=wake)
    return list(dict.fromkeys(humans))


def _publish(db: Session, t: Task, me: Member, type_: str, data: dict):
    ctx = _Ctx(db)
    p = ctx.projects.get(t.project_id)
    hub.queue(db, {"t": "task", "task": task_json(t, ctx)})
    emit_event(db, type_, t.project_id, t.channel_id, None, me.id,
               {"task": t.id, "title": t.title, "project": p.slug if p else None, "status": t.status,
                "to": ctx.members[t.assignee_id].name if t.assignee_id in ctx.members else None, **data})
    return ctx


# ------------------------------------------------------------------ REST
@router.get("/tasks")
def list_tasks(project: Optional[str] = None, status: str = "open", assignee: Optional[str] = None,
               creator: Optional[str] = None, fmt: str = "json", limit: int = 500, q: Optional[str] = None,
               closed_days: Optional[int] = None, part: Optional[str] = None, order: Optional[str] = None,
               before: Optional[str] = None,
               me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """status: open (todo+doing+review) | all | vergul bilan (todo,done). assignee/creator: nom | me | mine | none.
    mine — o'zim va (agent bo'lsam) egam. q — sarlavha/tavsif/qismlar bo'yicha qidiruv (ibora, topilmasa so'zlar).
    closed_days — status=all da done/cancelled'dan faqat oxirgi N kunda yangilanganlari (agent ro'yxati yengil bo'lsin)."""
    text_q = (q or "").strip()
    q = db.query(Task)
    for f in (part or "").replace(" ", "").lower().split(","):
        if f:
            q = q.filter(part_filter(f))
    if project:
        q = q.filter(Task.project_id == get_project(db, project).id)
    if status == "open":
        q = q.filter(Task.status.in_(OPEN))
    elif status and status != "all":
        sts = [s.strip() for s in status.split(",") if s.strip()]
        for s in sts:
            _check(s, STATUSES, "status")
        q = q.filter(Task.status.in_(sts))
    for cols, val in (((Task.assignee_id, Task.back_to, Task.front_to), assignee), ((Task.created_by,), creator)):
        if not val:
            continue
        if val == "none":
            q = q.filter(cols[0].is_(None))
            continue
        if val == "me":
            ids = {me.id}
        elif val == "mine":
            ids = acts_for(me)
        else:
            name = val.lstrip("@").lower()
            m = db.query(Member).filter(Member.name == name).first()
            if not m:
                raise HTTPException(404, f"'{name}' degan a'zo yo'q")
            ids = {m.id}
        q = q.filter(or_(*[c.in_(ids) for c in cols]))     # ijrochi: asosiy yoki backend/frontend qismi
    hidden = 0
    if closed_days and status == "all":
        old = datetime.utcnow() - timedelta(days=closed_days)
        stale = and_(Task.status.notin_(OPEN), Task.updated_at < old)
        hidden = q.filter(stale).count()
        q = q.filter(~stale)
    if text_q:
        base, q = q, None
        for fuzzy in (False, True):
            cond = text_filter(TASK_TEXT, text_q, fuzzy)
            if cond is not None and base.filter(cond).first():
                q = base.filter(cond)
                break
        if q is None:
            return PlainTextResponse(f"'{text_q}' bo'yicha task yo'q") if fmt == "compact" else []
    total = q.count() if fmt == "compact" else 0
    lim = max(1, min(limit, 2000))
    if order == "closed":
        # yopilganlar sahifalab (UI "Bajarildi"/"Bekor" ustuni): yopilgan vaqti bo'yicha, eng yangisi avval.
        # before = "<iso vaqt>~<id>" — oldingi sahifaning oxirgisi (cursor; orada yangi task yopilsa ham takror/tushish yo'q)
        key = func.coalesce(Task.done_at, Task.updated_at)
        if before:
            ts, _, bid = before.rpartition("~")
            try:
                at, bid = datetime.fromisoformat(ts.rstrip("Z")), int(bid)
            except ValueError:
                raise HTTPException(422, "before: <iso vaqt>~<id>")
            q = q.filter(or_(key < at, and_(key == at, Task.id < bid)))
        rows = q.order_by(key.desc(), Task.id.desc()).limit(lim).all()
    else:
        rows = q.order_by(Task.id.desc()).limit(lim).all()
    ctx = _Ctx(db)
    if fmt == "compact":
        out = [task_line(t, ctx, short=True) for t in rows]
        if total > len(rows):
            out.append(f"(+{total - len(rows)} ta yana — limit yoki q bilan toraytiring)")
        if hidden:
            out.append(f"(+{hidden} ta {closed_days} kundan eski yopilgan task ko'rsatilmadi — status=done|cancelled)")
        return PlainTextResponse("\n".join(out) or "task yo'q")
    return [task_json(t, ctx) for t in rows]


TASK_TEXT = (Task.title, Task.body, Task.body_back, Task.body_front)
PART_FILTERS = ("back", "back_done", "back_open", "front", "front_done", "front_open")


def part_filter(f: str):
    """Qism filtri: back|front — qismi bor; back_done — backend tayyor; back_open — backend qismi bor, hali tayyor emas.
    Vergul bilan birlashtiriladi (VA): back_done,front_open — backend tayyor, frontend kutyapti."""
    if f not in PART_FILTERS:
        raise HTTPException(422, "part filtri: " + " | ".join(PART_FILTERS) + " (vergul bilan bir nechtasi)")
    p, _, st = f.partition("_")
    body, to, done = getattr(Task, f"body_{p}"), getattr(Task, f"{p}_to"), getattr(Task, f"{p}_done_at")
    used = or_(and_(body.isnot(None), body != ""), to.isnot(None))
    if st == "done":
        return and_(used, done.isnot(None))
    if st == "open":
        return and_(used, done.is_(None))
    return used


def find_tasks(db: Session, text: str, project_id: Optional[int] = None, limit: int = 5):
    """search uchun: matni mos tasklar, avval ochiqlari. (ro'yxat, fuzzy bo'ldimi)"""
    base = db.query(Task)
    if project_id:
        base = base.filter(Task.project_id == project_id)
    for fuzzy in (False, True):
        cond = text_filter(TASK_TEXT, text, fuzzy)
        if cond is None:
            continue
        rows = (base.filter(cond).order_by(Task.status.in_(OPEN).desc(), Task.id.desc()).limit(limit).all())
        if rows:
            return rows, fuzzy
    return [], False


def similar_open(db: Session, project_id: int, title: str, exclude: Optional[int] = None) -> List[Task]:
    """Shu projectdagi sarlavhasi o'xshash ochiq tasklar (dublikat ogohlantirishi)."""
    rows = db.query(Task).filter(Task.project_id == project_id, Task.status.in_(OPEN)).all()
    return [t for t in rows if t.id != exclude and similar(title, t.title)][:5]


@router.get("/tasks/similar")
def tasks_similar(project: str, title: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """UI: yangi task sarlavhasi yozilayotganda o'xshash ochiq tasklar."""
    ctx = _Ctx(db)
    return [task_json(t, ctx) for t in similar_open(db, get_project(db, project).id, title)]


@router.post("/projects/{project}/tasks")
def create_task(project: str, body: TaskIn, fmt: str = "json",
                me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p = get_project(db, project)
    title, urgent = clean_title((body.title or "").strip())
    title, text = _text(title, body.body)
    status = _check(body.status or "todo", STATUSES, "status")
    priority = "high" if urgent else _check(body.priority or "normal", PRIORITIES, "priority")
    to = _member(db, body.assignee)
    ch = _channel(db, p, body.chan)
    src = db.get(Message, body.source_msg_id) if body.source_msg_id else None
    if body.source_msg_id and not src:
        raise HTTPException(422, f"xabar {body.source_msg_id} topilmadi")
    back_to, front_to = _member(db, body.back_to), _member(db, body.front_to)
    now = datetime.utcnow()
    t = Task(project_id=p.id, channel_id=ch.id if ch else None, title=title, body=text, status=status,
             priority=priority, assignee_id=to.id if to else None, created_by=me.id, updated_by=me.id,
             source_msg_id=body.source_msg_id, due_at=_due(body.due), created_at=now, updated_at=now,
             position=body.position if body.position is not None else now.timestamp(),
             done_at=now if status == "done" else None,
             body_back=_part_text(body.back), body_front=_part_text(body.front),
             back_to=back_to.id if back_to else None, front_to=front_to.id if front_to else None)
    db.add(t)
    db.flush()
    if src:                                 # manba xabar ham taskga bog'lanadi (avvalgi bog'i bo'lsa — ko'chadi)
        src.task_id = t.id
        src.task_part = norm_part(body.source_part) if body.source_part else author_part(t, src.author_id)
        hub.queue(db, {"t": "message_edit", "message": message_json(src, members_map(db), chan_addr_of(db, src.channel_id))})
    notify_names = _notify(db, t, me, True, None)
    ctx = _publish(db, t, me, "task.created", {"notify": notify_names})
    db.commit()
    if fmt == "compact":
        return PlainTextResponse("ok: " + task_line(t, ctx))
    return task_json(t, ctx)


@router.get("/tasks/{task_id}")
def get_task(task_id: int, fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    t = _get(db, task_id)
    ctx = _Ctx(db)
    if fmt == "compact":
        return PlainTextResponse(task_detail(t, ctx, db))
    return task_json(t, ctx)


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, fmt: str = "json",
               me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Faqat yuborilgan maydonlar o'zgaradi."""
    t = _get(db, task_id)
    if not can_edit(me, t):
        raise HTTPException(403, "agent faqat o'zi/egasi yozgan yoki o'ziga/egasiga berilgan taskni o'zgartira oladi")
    sent = body.__fields_set__
    old = _snap(t)
    old_assignee, old_status = t.assignee_id, t.status
    changed = []
    urgent = False
    if "title" in sent or "body" in sent:
        title, urgent = clean_title((body.title or "").strip()) if "title" in sent else (t.title, False)
        title, text = _text(title, body.body if "body" in sent else t.body)
        if title != t.title:
            t.title = title
            changed.append("title")
        if text != t.body:
            t.body = text
            changed.append("body")
    for part in PARTS:
        if part in sent:
            v = _part_text(getattr(body, part))
            if v != getattr(t, f"body_{part}"):
                setattr(t, f"body_{part}", v)
                changed.append(part)
        if f"{part}_to" in sent:
            to = _member(db, getattr(body, f"{part}_to"))
            if (to.id if to else None) != getattr(t, f"{part}_to"):
                setattr(t, f"{part}_to", to.id if to else None)
                changed.append(f"{part}_to")
        done = getattr(body, f"{part}_done")
        if f"{part}_done" in sent and done is not None and done != bool(getattr(t, f"{part}_done_at")):
            setattr(t, f"{part}_done_at", datetime.utcnow() if done else None)
            changed.append(f"{part}_done")
    if "status" in sent and body.status and body.status != t.status:
        t.status = _check(body.status, STATUSES, "status")
        t.done_at = datetime.utcnow() if t.status == "done" else None
        changed.append("status")
    if urgent and t.priority != "high":                 # sarlavhada 🔴/ZARUR edi → priority
        t.priority = "high"
        changed.append("priority")
    elif "priority" in sent and body.priority and body.priority != t.priority:
        t.priority = _check(body.priority, PRIORITIES, "priority")
        changed.append("priority")
    if "assignee" in sent:
        to = _member(db, body.assignee)
        if (to.id if to else None) != t.assignee_id:
            t.assignee_id = to.id if to else None
            changed.append("assignee")
    if "due" in sent:
        due = _due(body.due)
        if due != t.due_at:
            t.due_at = due
            changed.append("due")
    if "chan" in sent:
        ch = _channel(db, db.get(Project, t.project_id), body.chan)
        if (ch.id if ch else None) != t.channel_id:
            t.channel_id = ch.id if ch else None
            changed.append("chan")
    if "position" in sent and body.position is not None and body.position != t.position:
        t.position = body.position
        if not changed:                     # faqat joyi o'zgardi (sudrab tartiblash) — hodisa/bildirishnoma shart emas
            hub.queue(db, {"t": "task", "task": task_json(t, _Ctx(db))})
            db.commit()
    used = _parts_used(t)
    if (any(c.endswith("_done") for c in changed) and "status" not in changed and t.status in ("todo", "doing")
            and used and all(getattr(t, f"{p}_done_at") for p in used)):
        t.status = "review"                  # hamma qism tayyor → tekshiruvga
        changed.append("status")
    if changed:
        t.updated_at, t.updated_by = datetime.utcnow(), me.id
        notify_names = _notify(db, t, me, False, old)
        members = members_map(db)
        _publish(db, t, me, "task.updated", {
            "fields": changed, "notify": notify_names,
            "old_status": old_status if "status" in changed else None,
            "old_to": members[old_assignee].name if "assignee" in changed and old_assignee in members else None})
        db.commit()
    ctx = _Ctx(db)
    if fmt == "compact":
        return PlainTextResponse(("ok: " if changed else "o'zgarish yo'q: ") + task_line(t, ctx))
    return task_json(t, ctx)


@router.delete("/tasks/{task_id}")
def delete_task(task_id: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    t = _get(db, task_id)
    if not can_delete(me, t):
        raise HTTPException(403, "agent faqat o'zi yoki egasi yozgan taskni o'chira oladi")
    p = db.get(Project, t.project_id)
    hub.queue(db, {"t": "task", "task": {"id": t.id}, "deleted": True})
    db.query(Message).filter(Message.task_id == t.id).update({"task_id": None, "task_part": None},
                                                            synchronize_session=False)
    emit_event(db, "task.deleted", t.project_id, t.channel_id, None, me.id,
               {"task": t.id, "title": t.title, "project": p.slug if p else None})
    db.delete(t)
    db.commit()
    return {"ok": True, "id": task_id}


# ------------------------------------------------------------------ xabar ↔ task
@router.get("/tasks/{task_id}/messages")
def task_messages(task_id: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Taskga bog'langan xabarlar (eskisi birinchi). Manba xabar bog'lanmagan eski tasklarda u ham qo'shiladi."""
    t = _get(db, task_id)
    rows = db.query(Message).filter(Message.task_id == t.id).order_by(Message.id.desc()).limit(500).all()[::-1]
    if t.source_msg_id and all(x.id != t.source_msg_id for x in rows):
        src = db.get(Message, t.source_msg_id)
        if src:
            rows.insert(0, src)
    members = members_map(db)
    chans: Dict[int, str] = {}
    out = []
    for x in rows:
        if x.channel_id not in chans:
            chans[x.channel_id] = chan_addr_of(db, x.channel_id)
        out.append(message_json(x, members, chans[x.channel_id]))
    return out


def link_message(db: Session, me: Member, t: Optional[Task], msg_id: int, part: Optional[str], unlink: bool) -> Message:
    m = db.get(Message, msg_id)
    if not m:
        raise HTTPException(404, f"xabar {msg_id} topilmadi")
    if unlink:
        if m.task_id is None:
            return m
        cur = db.get(Task, m.task_id)
        if not (me.kind == "human" or m.author_id in acts_for(me) or (cur and can_edit(me, cur))):
            raise HTTPException(403, "agent faqat o'z xabarini yoki o'z taskidagi xabarni bog'dan chiqara oladi")
        m.task_id, m.task_part = None, None
        if cur and cur.source_msg_id == m.id:
            cur.source_msg_id = None
        t = cur
    else:
        part = norm_part(part)
        if m.task_id == t.id and m.task_part == part:
            return m
        new = m.task_id != t.id
        m.task_id, m.task_part = t.id, part
        if new:                                         # ijrochilar bilsin (xabar muallifi o'zi bo'lmasa)
            hub.queue(db, wake=task_link_note(db, t, m, me, members_map(db), {m.author_id}))
    hub.queue(db, {"t": "message_edit", "message": message_json(m, members_map(db), chan_addr_of(db, m.channel_id))})
    if t:
        hub.queue(db, {"t": "task", "task": task_json(t, _Ctx(db))})
    db.commit()
    return m


@router.post("/tasks/{task_id}/link")
def link(task_id: int, body: TaskLinkIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Xabarni taskga bog'lash (boshqa taskda bo'lsa — ko'chadi), qismini o'zgartirish yoki unlink=true — bog'dan chiqarish."""
    t = None if body.unlink else _get(db, task_id)
    m = link_message(db, me, t, body.msg, body.part, body.unlink)
    return message_json(m, members_map(db), chan_addr_of(db, m.channel_id))


# ------------------------------------------------------------------ agentlar uchun `task` tool'i (bitta endpoint)
# task get takrorlansa — faqat farq (agenti-biri har uyg'onganda bir xil 4 KB taskni qayta o'qirdi).
# Xotirada (bitta worker): (agent, task) → (updated_at, oxirgi bog'langan xabar id, qachon). Server qayta yoqilsa — to'liq.
_GET_SEEN: Dict[tuple, tuple] = {}
GET_SEEN_TTL = 2 * 3600


def _agent_get(db: Session, me: Member, t: Task, full: bool) -> str:
    ctx = _Ctx(db)
    last = db.query(func.max(Message.id)).filter(Message.task_id == t.id).scalar() or 0
    key, now = (me.id, t.id), datetime.utcnow()
    seen = _GET_SEEN.get(key)
    _GET_SEEN[key] = (t.updated_at, last, now)
    if len(_GET_SEEN) > 5000:
        for k in [k for k, v in _GET_SEEN.items() if (now - v[2]).total_seconds() > GET_SEEN_TTL]:
            _GET_SEEN.pop(k, None)
    if (full or me.kind != "agent" or not seen or seen[0] != t.updated_at
            or (now - seen[2]).total_seconds() > GET_SEEN_TTL):
        return task_detail(t, ctx, db)
    out = [task_line(t, ctx), f"(tavsif {local(seen[2]).strftime('%H:%M')} dan beri o'zgarmagan; "
                              f"avvalgi matn kontekstingizda bo'lmasa: task get id={t.id} full=true)"]
    new = db.query(Message).filter(Message.task_id == t.id, Message.id > seen[1]).order_by(Message.id).limit(25).all()
    if not new:
        out.append("yangi bog'langan xabar yo'q")
    else:
        out.append(f"yangi bog'langan xabarlar ({len(new)}; to'liq: get <id>):")
        for x in new:
            au = ctx.members.get(x.author_id)
            txt = flat(x.body)
            out.append(f"{x.id} {('[' + x.task_part + '] ') if x.task_part else ''}{who(au) if au else '?'} "
                       f"{local(x.created_at).strftime('%m-%d %H:%M')}: {txt[:160]}{'…' if len(txt) > 160 else ''}")
    return "\n".join(out)


@router.post("/tasks/agent")
def task_tool(a: TaskToolIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """MCP `task` tool'i: action = list | get | create | update | link | unlink | delete. Javob — ixcham matn."""
    act = (a.action or "list").strip().lower()
    if act == "list" and a.id:
        act = "get"
    if act == "list":
        # q bilan — hamma projectlardagi hammaga tegishli tasklar orasidan (dublikat qidirish uchun)
        assignee = a.to if a.to else (None if (a.project or a.q) else "mine")
        status = a.status or "open"
        pf = (a.part or "").strip().lower() or None
        if pf in ("back", "front", "backend", "frontend"):
            pf = pf[:4] if pf.startswith("back") else pf[:5]
        r = list_tasks(project=a.project, status=status, assignee=assignee, creator=None, fmt="compact",
                       limit=max(1, min(a.limit or 30, 100)), q=a.q, closed_days=7, part=pf, me=me, db=db)
        head = (f"{a.project} tasklari" if a.project else "qidiruv" if a.q else
                "sizga" + (" va egangizga" if me.kind == "agent" and me.owner_id else "") + " berilgan tasklar") + f" ({status}):"
        return PlainTextResponse(head + "\n" + r.body.decode())
    if act == "get":
        if not a.id:
            raise HTTPException(422, "id kerak")
        return PlainTextResponse(_agent_get(db, me, _get(db, a.id), bool(a.full)))
    if act == "create":
        project, chan = a.project, a.chan
        if a.msg:                       # xabardan task: project/kanal xabardan (UI "Task qilish" kabi, matn nusxalanmaydi)
            m = db.get(Message, a.msg)
            ch = db.get(Channel, m.channel_id) if m else None
            if not m or not can_see(me, ch):
                raise HTTPException(404, f"xabar {a.msg} topilmadi")
            p = db.get(Project, ch.project_id)
            if not project and p.slug == "dm":
                raise HTTPException(422, "shaxsiy (dm) xabardan task: project bering")
            project = project or p.slug
            if not chan and project == p.slug:
                chan = ch.slug
        if not project or not a.title:
            raise HTTPException(422, "create uchun title va project (yoki msg) kerak")
        if not a.force:                 # dublikat: xabar allaqachon taskda yoki o'xshash ochiq task bor
            ctx = _Ctx(db)
            src = db.get(Message, a.msg) if a.msg else None
            if src and src.task_id and (lt := db.get(Task, src.task_id)) and lt.status in OPEN:
                raise HTTPException(409, f"xabar {src.id} allaqachon task#{lt.id} ga bog'langan:\n"
                                         f"{task_line(lt, ctx, short=True)}\nO'shani ishlating (update/link) yoki baribir yaratish: force=true")
            sim = similar_open(db, get_project(db, project).id, a.title)
            if sim:
                raise HTTPException(409, "o'xshash ochiq task bor — yangisini ochmang, o'shani ishlating "
                                         "(task get / update / link msg=):\n" + "\n".join(task_line(t, ctx, short=True) for t in sim)
                                    + "\nBoshqa ish bo'lsa: shu create'ni force=true bilan takrorlang")
        body = TaskIn(title=a.title, body=a.body, assignee=a.to, priority=a.priority or "normal",
                      status=a.status or "todo", due=a.due, chan=chan, source_msg_id=a.msg, source_part=a.part,
                      back=a.back, front=a.front, back_to=a.back_to, front_to=a.front_to)
        return create_task(project, body, fmt="compact", me=me, db=db)
    if act in ("link", "unlink"):
        if not a.msg or (act == "link" and not a.id):
            raise HTTPException(422, "link uchun id (task) va msg (xabar id) kerak" if act == "link" else "unlink uchun msg kerak")
        t = _get(db, a.id) if act == "link" else None
        m = link_message(db, me, t, a.msg, a.part, act == "unlink")
        if act == "unlink":
            return PlainTextResponse(f"ok: xabar {a.msg} taskdan ajratildi")
        return PlainTextResponse(f"ok: xabar {m.id} → task#{t.id}" + (f" ({m.task_part})" if m.task_part else " (umumiy)"))
    if act == "delete":
        if not a.id:
            raise HTTPException(422, "delete uchun id kerak")
        title = _get(db, a.id).title
        delete_task(a.id, me=me, db=db)
        return PlainTextResponse(f"ok: task#{a.id} o'chirildi ({title})")
    if act == "update":
        if not a.id:
            raise HTTPException(422, "update uchun id kerak")
        fields = {k: getattr(a, k) for k in ("title", "body", "status", "priority", "due", "chan",
                                             "back", "front", "back_to", "front_to") if getattr(a, k) is not None}
        if a.to is not None:
            fields["assignee"] = a.to
        part = norm_part(a.part) if a.part else None
        if part and "status" in fields:                 # part=back status=done → faqat shu qism tayyor
            fields[f"{part}_done"] = fields.pop("status") == "done"
        if not fields:
            raise HTTPException(422, "o'zgartirish uchun kamida bitta maydon: status, to, title, body, back, front, back_to, front_to, priority, due, chan")
        return patch_task(a.id, TaskPatch(**fields), fmt="compact", me=me, db=db)
    raise HTTPException(422, "action: list | get | create | update | link | unlink | delete")
