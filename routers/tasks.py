"""Tasklar: project ichidagi vazifalar — kim yozdi (created_by), kim qiladi (assignee), holati.

Huquqlar (foydalanuvchi qarori): istalgan odam istalgan taskni o'zgartiradi/o'chiradi;
agent — o'zi yozgan yoki o'ziga biriktirilgan taskni o'zgartiradi, faqat o'zi yozganini o'chiradi.
Task yaratish va biriktirish — odam ham, agent ham (agent boshqa agentga task bera oladi).
"""
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from auth import current_member
from compact import local, who
from db import get_db
from hub import hub
from models import Channel, Member, Message, Notification, Project, Task
from schemas import TaskIn, TaskPatch, TaskToolIn
from security import scan_secret
from services import acts_for, emit_event, get_project, iso, members_map

router = APIRouter(prefix="/api")

STATUSES = ("todo", "doing", "review", "done", "cancelled")
OPEN = ("todo", "doing", "review")
PRIORITIES = ("low", "normal", "high")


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


def _text(title: Optional[str], body: Optional[str]):
    title = (title or "").strip()
    if not title:
        raise HTTPException(422, "task nomi (title) bo'sh")
    body = (body or "").strip() or None
    leak = scan_secret(title + "\n" + (body or ""))
    if leak:
        raise HTTPException(422, f"task bloklandi: secret topildi ({leak})")
    return title[:255], body


def _get(db: Session, task_id: int) -> Task:
    t = db.get(Task, task_id)
    if not t:
        raise HTTPException(404, f"task#{task_id} topilmadi")
    return t


def can_edit(me: Member, t: Task) -> bool:
    """Odam — hammasini; agent — o'zi yoki egasi yozgan / ularga berilgan taskni."""
    return me.kind == "human" or bool(acts_for(me) & {t.created_by, t.assignee_id})


def can_delete(me: Member, t: Task) -> bool:
    return me.kind == "human" or t.created_by in acts_for(me)


class _Ctx:
    """Project/kanal nomlari (ro'yxat chiqarishda har task uchun so'rov qilmaslik uchun)."""

    def __init__(self, db: Session):
        self.members = members_map(db)
        self.projects = {p.id: p for p in db.query(Project).all()}
        self.channels = {c.id: c for c in db.query(Channel).all()}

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
    }


def _pos(t: Task) -> float:
    return t.position if t.position is not None else t.created_at.timestamp()


def task_line(t: Task, ctx: _Ctx) -> str:
    """Agentlar uchun bitta qator: #12 [doing] !high Nomi — yozdi: ali → qiladi: @front-ai · muddat 11-30 · shop/api"""
    m = ctx.members
    pr = {"high": " !high", "low": " ↓low"}.get(t.priority, "")
    by = who(m[t.created_by]) if t.created_by in m else "?"
    to = who(m[t.assignee_id]) if t.assignee_id in m else "hech kim"
    p = ctx.projects.get(t.project_id)
    where = ctx.chan(t) or (p.slug if p else "?")
    bits = [f"#{t.id} [{t.status}]{pr} {t.title}", f"yozdi: {by} → qiladi: {to}"]
    if t.due_at:
        bits.append(f"muddat {t.due_at.strftime('%m-%d')}")
    bits.append(where)
    return " · ".join(bits)


def task_detail(t: Task, ctx: _Ctx) -> str:
    out = [task_line(t, ctx), f"yaratildi {local(t.created_at).strftime('%m-%d %H:%M')}"
           + (f", yangilandi {local(t.updated_at).strftime('%m-%d %H:%M')}" if t.updated_at != t.created_at else "")]
    if t.source_msg_id:
        out.append(f"manba xabar: {t.source_msg_id} (get {t.source_msg_id})")
    if t.body:
        out.append("")
        out.append(t.body)
    return "\n".join(out)


def _notify(db: Session, t: Task, me: Member, created: bool, old_assignee: Optional[int],
            old_status: Optional[str]) -> List[str]:
    """Kimga bildirish kerak: yangi bajaruvchiga; holat o'zgarsa — yozgan va bajaruvchiga (o'zgartirgan o'zidan tashqari).
    Agentlarga — inbox/wait bildirishnomasi; odamlar nomlari qaytariladi (hodisa data.notify → sayt/Telegram)."""
    members = members_map(db)
    rec: Dict[int, str] = {}
    title = t.title[:80]
    if t.assignee_id and t.assignee_id != me.id and (created or old_assignee != t.assignee_id):
        rec[t.assignee_id] = f"📋 task#{t.id} sizga berildi ({who(me)}): {title} — task get {t.id}"
    if not created and old_status != t.status:
        for mid in (t.created_by, t.assignee_id):
            if mid and mid != me.id and mid not in rec:
                rec[mid] = f"📋 task#{t.id} {old_status} → {t.status} ({who(me)}): {title}"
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
               creator: Optional[str] = None, fmt: str = "json", limit: int = 500,
               me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """status: open (todo+doing+review) | all | vergul bilan (todo,done). assignee/creator: nom | me | mine | none.
    mine — o'zim va (agent bo'lsam) egam."""
    q = db.query(Task)
    if project:
        q = q.filter(Task.project_id == get_project(db, project).id)
    if status == "open":
        q = q.filter(Task.status.in_(OPEN))
    elif status and status != "all":
        sts = [s.strip() for s in status.split(",") if s.strip()]
        for s in sts:
            _check(s, STATUSES, "status")
        q = q.filter(Task.status.in_(sts))
    for col, val in ((Task.assignee_id, assignee), (Task.created_by, creator)):
        if not val:
            continue
        if val == "me":
            q = q.filter(col == me.id)
        elif val == "mine":
            q = q.filter(col.in_(acts_for(me)))
        elif val == "none":
            q = q.filter(col.is_(None))
        else:
            name = val.lstrip("@").lower()
            m = db.query(Member).filter(Member.name == name).first()
            if not m:
                raise HTTPException(404, f"'{name}' degan a'zo yo'q")
            q = q.filter(col == m.id)
    rows = q.order_by(Task.id.desc()).limit(max(1, min(limit, 2000))).all()
    ctx = _Ctx(db)
    if fmt == "compact":
        return PlainTextResponse("\n".join(task_line(t, ctx) for t in rows) or "task yo'q")
    return [task_json(t, ctx) for t in rows]


@router.post("/projects/{project}/tasks")
def create_task(project: str, body: TaskIn, fmt: str = "json",
                me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p = get_project(db, project)
    title, text = _text(body.title, body.body)
    status = _check(body.status or "todo", STATUSES, "status")
    priority = _check(body.priority or "normal", PRIORITIES, "priority")
    to = _member(db, body.assignee)
    ch = _channel(db, p, body.chan)
    if body.source_msg_id and not db.get(Message, body.source_msg_id):
        raise HTTPException(422, f"xabar {body.source_msg_id} topilmadi")
    now = datetime.utcnow()
    t = Task(project_id=p.id, channel_id=ch.id if ch else None, title=title, body=text, status=status,
             priority=priority, assignee_id=to.id if to else None, created_by=me.id, updated_by=me.id,
             source_msg_id=body.source_msg_id, due_at=_due(body.due), created_at=now, updated_at=now,
             position=body.position if body.position is not None else now.timestamp(),
             done_at=now if status == "done" else None)
    db.add(t)
    db.flush()
    notify_names = _notify(db, t, me, True, None, None)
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
        return PlainTextResponse(task_detail(t, ctx))
    return task_json(t, ctx)


@router.patch("/tasks/{task_id}")
def patch_task(task_id: int, body: TaskPatch, fmt: str = "json",
               me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """Faqat yuborilgan maydonlar o'zgaradi."""
    t = _get(db, task_id)
    if not can_edit(me, t):
        raise HTTPException(403, "agent faqat o'zi/egasi yozgan yoki o'ziga/egasiga berilgan taskni o'zgartira oladi")
    sent = body.__fields_set__
    old_assignee, old_status = t.assignee_id, t.status
    changed = []
    if "title" in sent or "body" in sent:
        title, text = _text(body.title if "title" in sent else t.title, body.body if "body" in sent else t.body)
        if title != t.title:
            t.title = title
            changed.append("title")
        if text != t.body:
            t.body = text
            changed.append("body")
    if "status" in sent and body.status and body.status != t.status:
        t.status = _check(body.status, STATUSES, "status")
        t.done_at = datetime.utcnow() if t.status == "done" else None
        changed.append("status")
    if "priority" in sent and body.priority and body.priority != t.priority:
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
    if changed:
        t.updated_at, t.updated_by = datetime.utcnow(), me.id
        notify_names = _notify(db, t, me, False, old_assignee, old_status)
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
    emit_event(db, "task.deleted", t.project_id, t.channel_id, None, me.id,
               {"task": t.id, "title": t.title, "project": p.slug if p else None})
    db.delete(t)
    db.commit()
    return {"ok": True, "id": task_id}


# ------------------------------------------------------------------ agentlar uchun `task` tool'i (bitta endpoint)
@router.post("/tasks/agent")
def task_tool(a: TaskToolIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    """MCP `task` tool'i: action = list | get | create | update | delete. Javob — ixcham matn."""
    act = (a.action or "list").strip().lower()
    if act == "list" and a.id:
        act = "get"
    if act == "list":
        assignee = a.to if a.to else (None if a.project else "mine")
        r = list_tasks(project=a.project, status=a.status or "open", assignee=assignee, creator=None,
                       fmt="compact", limit=50, me=me, db=db)
        head = (f"{a.project} tasklari" if a.project else
                "sizga" + (" va egangizga" if me.kind == "agent" and me.owner_id else "") + " berilgan tasklar") + f" ({a.status or 'open'}):"
        return PlainTextResponse(head + "\n" + r.body.decode())
    if act == "get":
        if not a.id:
            raise HTTPException(422, "id kerak")
        return get_task(a.id, fmt="compact", me=me, db=db)
    if act == "create":
        project, chan = a.project, a.chan
        if a.msg:                       # xabardan task: project/kanal xabardan (UI "Task qilish" kabi, matn nusxalanmaydi)
            m = db.get(Message, a.msg)
            if not m:
                raise HTTPException(404, f"xabar {a.msg} topilmadi")
            ch = db.get(Channel, m.channel_id)
            p = db.get(Project, ch.project_id)
            if not project and p.slug == "dm":
                raise HTTPException(422, "shaxsiy (dm) xabardan task: project bering")
            project = project or p.slug
            if not chan and project == p.slug:
                chan = ch.slug
        if not project or not a.title:
            raise HTTPException(422, "create uchun title va project (yoki msg) kerak")
        body = TaskIn(title=a.title, body=a.body, assignee=a.to, priority=a.priority or "normal",
                      status=a.status or "todo", due=a.due, chan=chan, source_msg_id=a.msg)
        return create_task(project, body, fmt="compact", me=me, db=db)
    if act == "delete":
        if not a.id:
            raise HTTPException(422, "delete uchun id kerak")
        title = _get(db, a.id).title
        delete_task(a.id, me=me, db=db)
        return PlainTextResponse(f"ok: task#{a.id} o'chirildi ({title})")
    if act == "update":
        if not a.id:
            raise HTTPException(422, "update uchun id kerak")
        fields = {k: getattr(a, k) for k in ("title", "body", "status", "priority", "due", "chan") if getattr(a, k) is not None}
        if a.to is not None:
            fields["assignee"] = a.to
        if not fields:
            raise HTTPException(422, "o'zgartirish uchun kamida bitta maydon: status, to, title, body, priority, due, chan")
        return patch_task(a.id, TaskPatch(**fields), fmt="compact", me=me, db=db)
    raise HTTPException(422, "action: list | get | create | update | delete")
