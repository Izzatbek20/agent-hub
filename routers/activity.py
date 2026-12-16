"""Agent faolligi: yozish (stdio klient, hook) va ko'rish (UI: Faollik sahifasi, xabar belgilari, profil)."""
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from activity import hook_allowed, record_hook, record_tool
from auth import current_member, require_human
from db import get_db
from hub import hub
from models import AgentActivity, Channel, Member, Project
from services import iso, members_map

router = APIRouter(prefix="/api/activity")


def _agent(me: Member = Depends(current_member)) -> Member:
    if me.kind != "agent":
        raise HTTPException(403, "faqat agentlar uchun")
    return me


class ToolIn(BaseModel):
    tool: str
    args: dict = {}
    out: str = ""                 # javob boshi (send/ask uchun msg id'ni aniqlash); to'liq matn shart emas
    chars_out: Optional[int] = None
    ms: int = 0
    ok: bool = True
    error: Optional[str] = None
    transport: str = "stdio"
    client: Optional[str] = None


@router.post("/tool")
def post_tool(body: ToolIn, me: Member = Depends(_agent), db: Session = Depends(get_db)):
    """stdio MCP klienti har tool'dan keyin fonda yuboradi (HTTP MCP'da hub o'zi yozadi)."""
    tr = body.transport if body.transport in ("stdio-py", "stdio-node", "stdio") else "stdio"
    record_tool(db, me, tool=body.tool[:32], args=body.args, out=body.out[:300], ms=body.ms, ok=body.ok,
                error=body.error, transport=tr, client=body.client, chars_out=body.chars_out)
    return {"ok": True}


@router.post("/hook")
def post_hook(body: dict, request: Request, me: Member = Depends(_agent), db: Session = Depends(get_db)):
    """agenthub-wait.mjs: turn (tokenlar) | wake | session_start | session_end."""
    if not hook_allowed(me.id):
        raise HTTPException(429, "faollik: juda ko'p so'rov")
    return record_hook(db, me, body, client=request.headers.get("user-agent"))


# ------------------------------------------------------------------ ko'rish (odamlar)
def _own(q, db: Session, me: Member):
    """Agent faolligi: admin — hammaniki, boshqa odam — faqat o'z agentlariniki (owner_id = me)."""
    if me.is_admin:
        return q
    ids = [r[0] for r in db.query(Member.id).filter(Member.owner_id == me.id, Member.kind == "agent").all()]
    return q.filter(AgentActivity.member_id.in_(ids or [-1]))


def _scope_ok(r: AgentActivity, scope: Optional[str]) -> bool:
    """scope=agenthub — AgentHub ishi (boshqa ish turn'lari yo'q); scope=other — faqat --track bilan kelgan boshqa ish."""
    if scope not in ("agenthub", "other"):
        return True
    other = r.kind == "turn" and (r.data or {}).get("scope") == "other"
    return other if scope == "other" else not other


def _filters(q, db: Session, days: int, agent: Optional[str], project: Optional[str]):
    if days > 0:
        q = q.filter(AgentActivity.ts >= datetime.utcnow() - timedelta(days=days))
    if agent:
        m = db.query(Member.id).filter(Member.name == agent.lower()).first()
        q = q.filter(AgentActivity.member_id == (m[0] if m else -1))
    if project:
        p = db.query(Project.id).filter(Project.slug == project.lower()).first()
        q = q.filter(AgentActivity.project_id == (p[0] if p else -1))
    return q


def _tok(r: AgentActivity) -> int:
    return (r.input_tokens or 0) + (r.cache_write or 0) + (r.cache_read or 0) + (r.output_tokens or 0)


def _empty():
    return {"turns": 0, "wakes": 0, "tool_calls": 0, "replies": 0, "errors": 0, "input": 0, "cache_write": 0,
            "cache_read": 0, "output": 0, "thinking": 0, "tokens": 0, "cost_usd": 0.0, "tool_est_tokens": 0,
            "sessions": 0, "turn_ms": 0}


def _add(s: dict, r: AgentActivity):
    if r.kind == "turn":
        s["turns"] += 1
        s["input"] += r.input_tokens or 0
        s["cache_write"] += r.cache_write or 0
        s["cache_read"] += r.cache_read or 0
        s["output"] += r.output_tokens or 0
        s["thinking"] += r.thinking_tokens or 0
        s["tokens"] += _tok(r)
        s["cost_usd"] += r.cost_usd or 0
        s["turn_ms"] += r.ms or 0
    elif r.kind == "tool":
        s["tool_calls"] += 1
        s["tool_est_tokens"] += r.est_tokens or 0
        if not r.ok:
            s["errors"] += 1
        if r.tool in ("send", "ask") and r.ok and r.message_id:
            s["replies"] += 1
    elif r.kind == "wake":
        s["wakes"] += 1
    elif r.kind == "session" and r.tool == "start":
        s["sessions"] += 1


def _round(s: dict) -> dict:
    s["cost_usd"] = round(s["cost_usd"], 4)
    return s


@router.get("/summary")
def summary(days: int = 7, agent: Optional[str] = None, project: Optional[str] = None, scope: Optional[str] = None,
            me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Umumiy ko'rsatkichlar + kunlar, agentlar, tool'lar, kanallar, modellar bo'yicha. scope: agenthub | other."""
    rows = _own(_filters(db.query(AgentActivity), db, days, agent, project), db, me).order_by(AgentActivity.id).all()
    split = {k: {"turns": 0, "tokens": 0, "cost_usd": 0.0} for k in ("agenthub", "other")}
    tracking = set()
    for r in rows:
        if r.kind == "turn":
            d = r.data or {}
            sp = split["other" if d.get("scope") == "other" else "agenthub"]
            sp["turns"] += 1
            sp["tokens"] += _tok(r)
            sp["cost_usd"] += r.cost_usd or 0
            if d.get("track"):
                tracking.add(r.member_id)
    rows = [r for r in rows if _scope_ok(r, scope)]
    members = members_map(db)
    total = _empty()
    by_day: Dict[str, dict] = defaultdict(_empty)
    by_agent: Dict[int, dict] = defaultdict(_empty)
    by_tool: Dict[str, dict] = defaultdict(lambda: {"calls": 0, "errors": 0, "ms": [], "chars_out": 0, "est_tokens": 0})
    by_chan: Dict[int, dict] = defaultdict(_empty)
    by_model: Dict[str, dict] = defaultdict(lambda: {"turns": 0, "requests": 0, "tokens": 0, "input": 0, "output": 0,
                                                     "cache_read": 0, "cache_write": 0, "cost_usd": 0.0})
    by_asker: Dict[int, dict] = defaultdict(lambda: {"wakes": 0})
    transports: Dict[str, int] = defaultdict(int)
    reply_s: List[int] = []
    last: Dict[int, datetime] = {}
    turn_tools: Dict[str, int] = defaultdict(int)
    for r in rows:
        _add(total, r)
        _add(by_day[r.ts.strftime("%Y-%m-%d")], r)
        _add(by_agent[r.member_id], r)
        last[r.member_id] = r.ts
        if r.channel_id:
            _add(by_chan[r.channel_id], r)
        if r.kind == "tool":
            t = by_tool[r.tool or "?"]
            t["calls"] += 1
            t["errors"] += 0 if r.ok else 1
            if r.tool not in ("wait",) and r.ms is not None:
                t["ms"].append(r.ms)
            t["chars_out"] += r.chars_out or 0
            t["est_tokens"] += r.est_tokens or 0
            transports[r.transport or "?"] += 1
        elif r.kind == "turn":
            d = r.data or {}
            parts = d.get("models") if isinstance(d.get("models"), list) else None
            if parts:     # model bo'yicha aniq bo'linma (yangi hook)
                for p in parts:
                    mm = by_model[p.get("model") or "?"]
                    mm["turns"] += 1
                    mm["requests"] += p.get("requests") or 0
                    mm["input"] += p.get("input") or 0
                    mm["output"] += p.get("output") or 0
                    mm["cache_read"] += p.get("cache_read") or 0
                    cw = (p.get("cache_write_5m") or 0) + (p.get("cache_write_1h") or 0)
                    mm["cache_write"] += cw
                    mm["tokens"] += (p.get("input") or 0) + (p.get("output") or 0) + (p.get("cache_read") or 0) + cw
                    mm["cost_usd"] += p.get("cost_usd") or 0
            else:
                mm = by_model[r.model or "?"]
                mm["turns"] += 1
                mm["requests"] += r.requests or 0
                mm["input"] += r.input_tokens or 0
                mm["output"] += r.output_tokens or 0
                mm["cache_read"] += r.cache_read or 0
                mm["cache_write"] += r.cache_write or 0
                mm["tokens"] += _tok(r)
                mm["cost_usd"] += r.cost_usd or 0
            if d.get("reply_s") is not None:
                reply_s.append(d["reply_s"])
            for k, v in (d.get("tools") or {}).items():
                turn_tools[k] += v
        elif r.kind == "wake":
            frm = (r.data or {}).get("from")
            if frm:
                by_asker[frm]["wakes"] += 1

    def mname(i):
        m = members.get(i)
        return m.name if m else f"#{i}"

    chan_names = {}
    if by_chan:
        for cid, slug, pslug in (db.query(Channel.id, Channel.slug, Project.slug)
                                 .join(Project, Project.id == Channel.project_id)
                                 .filter(Channel.id.in_(list(by_chan))).all()):
            chan_names[cid] = f"{pslug}/{slug}"

    reply_s.sort()
    agents = []
    for aid, s in by_agent.items():
        m = members.get(aid)
        owner = members.get(m.owner_id) if m and m.owner_id else None
        agents.append({**_round(s), "name": mname(aid), "owner": owner.name if owner else None,
                       "last_at": iso(last.get(aid)), **hub.presence_of(aid)})
    agents.sort(key=lambda x: (-x["tokens"], -x["tool_calls"]))
    tools = []
    for name, t in by_tool.items():
        ms = sorted(t.pop("ms"))
        tools.append({"tool": name, **t, "avg_ms": round(sum(ms) / len(ms)) if ms else None,
                      "p90_ms": ms[int(len(ms) * 0.9)] if ms else None})
    tools.sort(key=lambda x: -x["calls"])
    return {
        "days": days, "total": _round(total),
        "cache_hit": round(total["cache_read"] / max(1, total["input"] + total["cache_write"] + total["cache_read"]), 3),
        "reply_s": {"avg": round(sum(reply_s) / len(reply_s)) if reply_s else None,
                    "median": reply_s[len(reply_s) // 2] if reply_s else None, "n": len(reply_s)},
        "by_day": [{"day": k, **_round(v)} for k, v in sorted(by_day.items())],
        "agents": agents,
        "tools": tools,
        "turn_tools": sorted(({"tool": k, "calls": v} for k, v in turn_tools.items()), key=lambda x: -x["calls"])[:25],
        "channels": sorted(({"chan": chan_names.get(k, f"#{k}"), **_round(v)} for k, v in by_chan.items()),
                           key=lambda x: (-x["tokens"], -x["tool_calls"]))[:20],
        "models": sorted(({"model": k, **{**v, "cost_usd": round(v["cost_usd"], 4)}} for k, v in by_model.items()),
                         key=lambda x: -x["tokens"]),
        "askers": sorted(({"name": mname(k), **v} for k, v in by_asker.items()), key=lambda x: -x["wakes"])[:15],
        "transports": dict(transports),
        "scope": scope if scope in ("agenthub", "other") else None,
        "split": {k: {**v, "cost_usd": round(v["cost_usd"], 4)} for k, v in split.items()},
        "tracking": sorted(mname(i) for i in tracking),
    }


def _row(r: AgentActivity, members, chans) -> dict:
    m = members.get(r.member_id)
    out = {"id": r.id, "kind": r.kind, "ts": iso(r.ts), "agent": m.name if m else None, "session_id": r.session_id,
           "turn_id": r.turn_id, "tool": r.tool, "transport": r.transport, "client": r.client,
           "chan": chans.get(r.channel_id), "msg_id": r.message_id, "ok": r.ok, "error": r.error, "ms": r.ms,
           "data": r.data or {}}
    if r.kind == "tool":
        out.update(chars_in=r.chars_in, chars_out=r.chars_out, est_tokens=r.est_tokens)
    if r.kind == "turn":
        out.update(model=r.model, requests=r.requests, input=r.input_tokens, cache_write=r.cache_write,
                   cache_read=r.cache_read, output=r.output_tokens, thinking=r.thinking_tokens, tokens=_tok(r),
                   cost_usd=r.cost_usd)
    return out


def _chans(db: Session, rows) -> dict:
    ids = {r.channel_id for r in rows if r.channel_id}
    if not ids:
        return {}
    return {cid: f"{p}/{s}" for cid, s, p in db.query(Channel.id, Channel.slug, Project.slug)
            .join(Project, Project.id == Channel.project_id).filter(Channel.id.in_(ids)).all()}


@router.get("/feed")
def feed(days: int = 0, agent: Optional[str] = None, project: Optional[str] = None, kind: Optional[str] = None,
         session: Optional[str] = None, turn: Optional[int] = None, before: Optional[int] = None, limit: int = 100,
         scope: Optional[str] = None, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Xom jurnal (eng yangisi birinchi). session/turn bilan — bitta sessiya yoki turn tafsiloti."""
    q = _own(_filters(db.query(AgentActivity), db, days, agent, project), db, me)
    if kind:
        q = q.filter(AgentActivity.kind.in_(kind.split(",")))
    if session:
        q = q.filter(AgentActivity.session_id == session)
    if turn:
        q = q.filter((AgentActivity.id == turn) | (AgentActivity.turn_id == turn))
    if before:
        q = q.filter(AgentActivity.id < before)
    rows = q.order_by(AgentActivity.id.desc()).limit(max(1, min(limit, 500))).all()
    rows = [r for r in rows if _scope_ok(r, scope)]
    members, chans = members_map(db), _chans(db, rows)
    return {"items": [_row(r, members, chans) for r in rows]}


@router.get("/sessions")
def sessions(days: int = 7, agent: Optional[str] = None, project: Optional[str] = None, limit: int = 50,
             scope: Optional[str] = None, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Claude Code sessiyalari: qachon ochildi/yopildi, nechta turn, token, narx, javoblar."""
    rows = (_own(_filters(db.query(AgentActivity), db, days, agent, None), db, me)
            .filter(AgentActivity.session_id.isnot(None)).order_by(AgentActivity.id).all())
    pid = None
    if project:
        p = db.query(Project.id).filter(Project.slug == project.lower()).first()
        pid = p[0] if p else -1
    members = members_map(db)
    ss: Dict[str, dict] = {}
    for r in rows:
        if not _scope_ok(r, scope):
            continue
        s = ss.get(r.session_id)
        if not s:
            m = members.get(r.member_id)
            s = ss[r.session_id] = {"session_id": r.session_id, "agent": m.name if m else None, "first": r.ts,
                                    "last": r.ts, "started": None, "ended": None, "cwd": None, "projects": set(),
                                    **_empty()}
        s["last"] = r.ts
        _add(s, r)
        if r.project_id:
            s["projects"].add(r.project_id)
        if r.kind == "session":
            s["started" if r.tool == "start" else "ended"] = iso(r.ts)
            s["cwd"] = s["cwd"] or (r.data or {}).get("cwd")
        if r.kind == "turn" and not s["cwd"]:
            s["cwd"] = (r.data or {}).get("cwd")
    out = []
    for s in ss.values():
        if pid is not None and pid not in s["projects"]:
            continue
        s.pop("projects")
        s["first"], s["last"] = iso(s["first"]), iso(s["last"])
        if s["cwd"]:
            s["cwd"] = s["cwd"].replace("\\", "/").rstrip("/").split("/")[-1]
        out.append(_round(s))
    out.sort(key=lambda x: x["last"] or "", reverse=True)
    return {"items": out[:max(1, min(limit, 200))]}


@router.get("/messages")
def by_messages(ids: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Xabar belgisi uchun: shu xabarni yozgan turn qancha token/vaqt sarfladi. ids=1,2,3 (≤200)."""
    try:
        want = [int(x) for x in ids.split(",") if x.strip()][:200]
    except ValueError:
        raise HTTPException(422, "ids — vergul bilan raqamlar")
    if not want:
        return {}
    tools = (_own(db.query(AgentActivity), db, me).filter(AgentActivity.kind == "tool",
                                                         AgentActivity.tool.in_(("send", "ask")),
                                                         AgentActivity.message_id.in_(want)).all())
    turn_ids = {t.turn_id for t in tools if t.turn_id}
    turns = {t.id: t for t in db.query(AgentActivity).filter(AgentActivity.id.in_(turn_ids)).all()} if turn_ids else {}
    out = {}
    for t in tools:
        tr = turns.get(t.turn_id)
        item = {"tool_ms": t.ms, "transport": t.transport}
        if tr:
            d = tr.data or {}
            item.update(turn_id=tr.id, tokens=_tok(tr), output=tr.output_tokens, cache_read=tr.cache_read,
                        cost_usd=tr.cost_usd, ms=tr.ms, model=tr.model, trigger=tr.tool, reply_s=d.get("reply_s"),
                        tools=sum((d.get("tools") or {}).values()), shared=len(d.get("replies") or []))
        out[str(t.message_id)] = item
    return out
