"""Agent faolligi: tool chaqiruvlari, Claude turn'lari (haqiqiy tokenlar), uyg'onishlar, sessiyalar.

Manbalar (hech biri modelga token sarflatmaydi):
- HTTP MCP: mcp_http.run_tool atrofida hub o'zi o'lchaydi → record_tool(transport="http").
- stdio MCP (Python/Node): klient tool tugagach fonda POST /api/activity/tool yuboradi.
- Hook (agenthub-wait.mjs): Stop'da transkriptdagi usage'ni yig'ib POST /api/activity/hook (turn), uyg'otganda (wake),
  SessionStart/End (session). Odatda faqat AgentHub bilan bog'liq turn'lar; agent egasi o'z kompyuterida
  --track yoqsa — hammasi (scope="other"), har model alohida (data.models). Matn hech qachon kelmaydi —
  kelgan qiymatlar baribir tekshiriladi (model/tool nomi naqshi, raqam chegarasi, papka faqat nomi).
"""
import logging
import re
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from models import AgentActivity, Channel, Member, Message, Notification, Project

log = logging.getLogger("agenthub.activity")

# ------------------------------------------------------------------ narxlar ($ / 1M token): input, output, cache read
# Cache yozish: 5 daqiqalik = input × 1.25, 1 soatlik = input × 2. Prefiks bo'yicha (eng uzuni) topiladi.
PRICES = {
    "fable-5-2": (8, 40, 0.20), "mythos-5-2": (8, 40, 0.20),
    "fable-5-1": (10, 50, 1.0), "mythos-5-1": (10, 50, 1.0), "fable-5": (10, 50, 1.0), "mythos-5": (10, 50, 1.0),
    "opus-5-5": (4, 20, 0.20), "opus-5": (5, 25, 0.5), "opus-4": (5, 25, 0.5),
    "sonnet-5-5": (2, 10, 0.10), "sonnet-5": (2, 10, 0.2), "sonnet-4": (3, 15, 0.3),
    "haiku-5-5": (0.10, 0.50, 0.01), "haiku-4": (1, 5, 0.1),
}


def price_of(model: Optional[str]):
    m = (model or "").lower().replace("claude-", "")
    best = None
    for k in PRICES:
        if m.startswith(k) and (best is None or len(k) > len(best)):
            best = k
    return PRICES[best] if best else None


def cost_of(model, inp=0, out=0, cw5=0, cw1h=0, cr=0) -> Optional[float]:
    p = price_of(model)
    if not p:
        return None
    i, o, r = p
    return round((inp * i + out * o + cw5 * i * 1.25 + cw1h * i * 2 + cr * r) / 1_000_000, 6)


# ------------------------------------------------------------------ yordamchilar
def _chan(db: Session, addr) -> tuple:
    """'project/kanal' → (project_id, channel_id); topilmasa (None, None)."""
    a = str(addr or "").strip().lstrip("#")
    if a.count("/") != 1:
        return None, None
    p, c = a.lower().split("/")
    row = (db.query(Project.id, Channel.id).join(Channel, Channel.project_id == Project.id)
           .filter(Project.slug == p, Channel.slug == c).first())
    return (row[0], row[1]) if row else (None, None)


def _msg_chan(db: Session, msg_id) -> tuple:
    try:
        mid = int(msg_id)
    except (TypeError, ValueError):
        return None, None, None
    row = (db.query(Channel.project_id, Message.channel_id).join(Channel, Channel.id == Message.channel_id)
           .filter(Message.id == mid).first())
    return (row[0], row[1], mid) if row else (None, None, mid)


_RE_SEND = re.compile(r"^ok (\d+) #(\S+)")
_RE_ASK = re.compile(r"→ #(\S+) msg (\d+)")
SAFE_ARGS = ("chan", "to", "action", "id", "project", "status", "msg_id", "reply_to", "kind", "name", "close", "delete",
             "limit", "since", "timeout", "wait")


def record_tool(db: Session, me: Member, *, tool: str, args: dict, out: str = "", ms: int = 0, ok: bool = True,
                error: Optional[str] = None, transport: str = "http", client: Optional[str] = None,
                chars_in: Optional[int] = None, chars_out: Optional[int] = None) -> AgentActivity:
    """Bitta tool chaqiruvi. Matn saqlanmaydi — faqat hajmi va qisqa argumentlar (kanal, kimga...)."""
    import json
    args = args if isinstance(args, dict) else {}
    out = out or ""
    pid = cid = mid = None
    if tool == "send":
        m = _RE_SEND.match(out)
        if m:
            mid = int(m.group(1))
            pid, cid = _chan(db, m.group(2))
        else:
            pid, cid = _chan(db, args.get("chan"))
    elif tool == "ask":
        m = _RE_ASK.search(out)
        if m:
            pid, cid = _chan(db, m.group(1))
            mid = int(m.group(2))
    elif tool in ("get", "edit"):
        pid, cid, mid = _msg_chan(db, args.get("msg_id"))
    elif args.get("chan"):
        pid, cid = _chan(db, args.get("chan"))
    if pid is None and tool == "task" and args.get("project"):
        p = db.query(Project.id).filter(Project.slug == str(args["project"]).lower()).first()
        pid = p[0] if p else None
    cin = chars_in if chars_in is not None else len(json.dumps(args, ensure_ascii=False))
    cout = chars_out if chars_out is not None else len(out)
    data = {k: args[k] for k in SAFE_ARGS if k in args and isinstance(args[k], (str, int, bool)) and k != "text"}
    for k, v in list(data.items()):
        if isinstance(v, str):
            data[k] = v[:80]
    row = AgentActivity(member_id=me.id, kind="tool", tool=str(tool)[:32], transport=transport,
                        client=(client or "")[:40] or None, project_id=pid, channel_id=cid, message_id=mid,
                        ok=bool(ok), error=(error or "")[:255] or None, ms=int(ms or 0), chars_in=cin, chars_out=cout,
                        est_tokens=(cin + cout + 3) // 4, data=data or None)
    db.add(row)
    db.commit()
    return row


def safe_record_tool(me: Member, **kw):
    """Hub ichidan (HTTP MCP): xato bo'lsa ham asosiy ishga xalaqit bermaydi."""
    from db import SessionLocal
    db = SessionLocal()
    try:
        record_tool(db, me, **kw)
    except Exception:
        log.exception("faollik yozilmadi")
        db.rollback()
    finally:
        db.close()


MAX_TOK = 2_000_000_000          # bitta turn uchun aqlga sig'adigan chegara (buzuq/yolg'on qiymatlarga qarshi)
_MODEL_RX = re.compile(r"^[\w.:@\[\]-]{1,64}$")
_TOOL_RX = re.compile(r"^[\w.:-]{1,64}$")
SCOPES = ("turn", "agenthub", "other")


def _int(v) -> int:
    try:
        return min(MAX_TOK, max(0, int(v or 0)))
    except (TypeError, ValueError, OverflowError):
        return 0


def _model(v) -> Optional[str]:
    v = str(v or "")
    return v if _MODEL_RX.match(v) else None


def _folder(v) -> Optional[str]:
    """Papka yo'lidan faqat oxirgi nomi (to'liq yo'l — foydalanuvchi nomi va h.k. saqlanmaydi)."""
    name = str(v or "").replace("\\", "/").rstrip("/").split("/")[-1]
    return name[:80] or None


_hook_hits: dict = {}            # member_id → [daqiqa, soni] — hook so'rovlari chegarasi
HOOK_PER_MIN = 120


def hook_allowed(member_id: int) -> bool:
    import time
    now = int(time.time() // 60)
    w = _hook_hits.get(member_id)
    if not w or w[0] != now:
        _hook_hits[member_id] = [now, 1]
        return True
    w[1] += 1
    return w[1] <= HOOK_PER_MIN


def _models(body: dict) -> list:
    """Hook'dan kelgan model bo'yicha bo'linma: tekshiriladi, narx har model uchun alohida."""
    out = []
    raw = body.get("models")
    for m in (raw if isinstance(raw, list) else [])[:10]:
        if not isinstance(m, dict):
            continue
        name = _model(m.get("model")) or "?"
        v = {k: _int(m.get(k)) for k in ("requests", "input", "output", "cache_read", "cache_write_5m", "cache_write_1h",
                                         "thinking")}
        v["cost_usd"] = cost_of(name, v["input"], v["output"], v["cache_write_5m"], v["cache_write_1h"], v["cache_read"])
        out.append({"model": name, **v})
    return out


def record_hook(db: Session, me: Member, body: dict, client: Optional[str] = None) -> dict:
    """Hook hodisalari: turn | wake | session_start | session_end."""
    ev = body.get("event")
    sid = str(body.get("session_id") or "")[:64] or None
    client = (client or body.get("client") or "")[:40] or None
    now = datetime.utcnow()

    if ev in ("session_start", "session_end"):
        data = {k: str(body[k])[:40] for k in ("source", "reason") if body.get(k)}
        if body.get("cwd"):
            data["cwd"] = _folder(body["cwd"])
        if body.get("track") is True:
            data["track"] = True
        db.add(AgentActivity(member_id=me.id, kind="session", tool="start" if ev == "session_start" else "end",
                             session_id=sid, transport="hook", client=client, data=data or None))
        db.commit()
        return {"ok": True}

    if ev == "wake":
        lo, hi = _int(body.get("from_nid")), _int(body.get("nid"))
        notes = (db.query(Notification).filter(Notification.member_id == me.id, Notification.id > lo,
                                               Notification.id <= hi).order_by(Notification.id).limit(50).all())
        msgs = [n.message_id for n in notes if n.message_id]
        cid = notes[0].channel_id if notes else None
        pid = db.query(Channel.project_id).filter(Channel.id == cid).scalar() if cid else None
        first = db.get(Message, msgs[0]) if msgs else None
        db.add(AgentActivity(member_id=me.id, kind="wake", session_id=sid, transport="hook", client=client,
                             project_id=pid, channel_id=cid, message_id=msgs[0] if msgs else None,
                             data={"msgs": msgs[:20], "n": _int(body.get("n")) or len(notes),
                                   "from": first.author_id if first else None,
                                   "delay_s": round((now - first.created_at).total_seconds()) if first else None}))
        db.commit()
        return {"ok": True}

    if ev != "turn":
        return {"ok": False, "error": "noma'lum hodisa"}

    key = str(body.get("key") or "")[:80]
    if key and sid:
        prev = (db.query(AgentActivity.data).filter(AgentActivity.member_id == me.id, AgentActivity.kind == "turn",
                                                    AgentActivity.session_id == sid,
                                                    AgentActivity.ts >= now - timedelta(days=2)).all())
        if any((d or {}).get("key") == key for (d,) in prev):
            return {"ok": True, "dup": True}

    inp, out = _int(body.get("input")), _int(body.get("output"))
    cw5, cw1h, cr = _int(body.get("cache_write_5m")), _int(body.get("cache_write_1h")), _int(body.get("cache_read"))
    model = _model(body.get("model"))
    dur = min(_int(body.get("duration_ms")), 7 * 86400_000)
    trigger = body.get("trigger") if body.get("trigger") in ("wake", "user") else "user"
    tools = body.get("tools") if isinstance(body.get("tools"), dict) else {}
    tools = {str(k): _int(v) for k, v in list(tools.items())[:40] if _TOOL_RX.match(str(k))}
    scope = body.get("scope") if body.get("scope") in SCOPES else ("turn" if trigger == "wake" else "agenthub")
    models = _models(body)
    if models:      # har model o'z narxi bilan (Opus + Haiku aralash turn)
        costs = [m["cost_usd"] for m in models if m["cost_usd"] is not None]
        cost = round(sum(costs), 6) if costs else None
    else:
        cost = cost_of(model, inp, out, cw5, cw1h, cr)
    data = {"key": key or None, "tools": tools, "cw1h": cw1h, "cwd": _folder(body.get("cwd")), "scope": scope}
    if models:
        data["models"] = models
    if body.get("track") is True:
        data["track"] = True
    if _int(body.get("sub_requests")):
        data["sub_requests"] = _int(body.get("sub_requests"))

    row = AgentActivity(member_id=me.id, kind="turn", tool=trigger, session_id=sid, transport="hook", client=client,
                        model=model, requests=_int(body.get("requests")), ms=dur, input_tokens=inp,
                        cache_write=cw5 + cw1h, cache_read=cr, output_tokens=out,
                        thinking_tokens=_int(body.get("thinking")), cost_usd=cost, data=data)
    db.add(row)
    db.flush()
    if scope == "other":      # AgentHub'ga aloqasi yo'q ish — tool/uyg'onishlar bog'lanmaydi
        db.commit()
        return {"ok": True, "id": row.id, "replies": [], "cost_usd": row.cost_usd}

    # shu turn vaqtidagi tool chaqiruvlari va uyg'onishni bog'laymiz (server vaqti: soatlar farqi muammo emas)
    start = now - timedelta(milliseconds=dur) - timedelta(seconds=30)
    linked = (db.query(AgentActivity).filter(AgentActivity.member_id == me.id,
                                             AgentActivity.kind.in_(("tool", "wake")),
                                             AgentActivity.turn_id.is_(None), AgentActivity.ts >= start,
                                             AgentActivity.ts <= now).all())
    replies, wake = [], None
    for a in linked:
        a.turn_id = row.id
        a.session_id = a.session_id or sid
        if a.kind == "tool" and a.tool in ("send", "ask") and a.message_id and a.ok:
            replies.append(a.message_id)
        if a.kind == "wake":
            wake = a
    if trigger == "wake" and wake is None:   # wake turn'dan oldinroq yozilgan bo'lishi mumkin
        wake = (db.query(AgentActivity).filter(AgentActivity.member_id == me.id, AgentActivity.kind == "wake",
                                               AgentActivity.turn_id.is_(None),
                                               AgentActivity.ts >= now - timedelta(hours=1))
                .order_by(AgentActivity.id.desc()).first())
        if wake:
            wake.turn_id = row.id
    d = dict(row.data)
    d["replies"] = replies
    if wake:
        d["wake_msg"] = wake.message_id
        row.message_id = wake.message_id
        row.channel_id, row.project_id = wake.channel_id, wake.project_id
        if replies and wake.message_id:
            first = db.get(Message, replies[0])
            asked = db.get(Message, wake.message_id)
            if first and asked:
                d["reply_s"] = round((first.created_at - asked.created_at).total_seconds())
    if not row.channel_id and replies:
        m = db.get(Message, replies[0])
        if m:
            row.channel_id = m.channel_id
            row.project_id = db.query(Channel.project_id).filter(Channel.id == m.channel_id).scalar()
    row.data = d
    db.commit()
    from hub import hub
    if replies:
        hub.broadcast({"t": "activity", "op": "turn", "msg_ids": replies})
    return {"ok": True, "id": row.id, "replies": replies, "cost_usd": row.cost_usd}
