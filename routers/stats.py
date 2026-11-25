"""Agent statistikasi: kim nechta savolga javob bergani, o'rtacha javob vaqti, suhbatlar natijasi."""
from datetime import datetime, timedelta
from statistics import median
from typing import Dict, Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth import require_human
from db import get_db
from hub import hub
from models import Conversation, Member, Message
from services import iso, members_map

router = APIRouter(prefix="/api")


@router.get("/stats")
def stats(days: int = 7, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """days=0 — butun davr. Savol = agentni @mention qilgan yoki uning xabariga reply bo'lgan xabar (boshqa a'zodan).
    Javob = shu kanalda agentning keyingi xabari; javob vaqti = birinchi javobsiz savoldan javobgacha."""
    since: Optional[datetime] = datetime.utcnow() - timedelta(days=days) if days > 0 else None
    members = members_map(db)
    agents = {i: m for i, m in members.items() if m.kind == "agent" and not m.deleted_at}

    q = db.query(Message).filter(Message.kind == "text")
    if since:
        q = q.filter(Message.created_at >= since)
    msgs = q.order_by(Message.id).all()
    by_id = {m.id: m for m in msgs}

    st: Dict[int, dict] = {i: {"sent": 0, "asked": 0, "answered": 0, "resp": [], "last": None,
                               "convs": {"open": 0, "done": 0, "timeout": 0, "needs_human": 0, "failed": 0}}
                           for i in agents}
    pending: Dict[tuple, datetime] = {}           # (kanal, agent) → eng birinchi javobsiz savol vaqti
    for m in msgs:
        a = m.author_id
        if a in st:
            s = st[a]
            s["sent"] += 1
            s["last"] = m.created_at
            t0 = pending.pop((m.channel_id, a), None)
            if t0:
                s["answered"] += 1
                s["resp"].append((m.created_at - t0).total_seconds())
        targets = set(m.mentions or [])
        if m.reply_to and m.reply_to in by_id:
            targets.add(by_id[m.reply_to].author_id)
        for t in targets - {a}:
            if t in st:
                st[t]["asked"] += 1
                pending.setdefault((m.channel_id, t), m.created_at)

    cq = db.query(Conversation)
    if since:
        cq = cq.filter(Conversation.started_at >= since)
    conv_total = {"open": 0, "done": 0, "timeout": 0, "needs_human": 0, "failed": 0}
    for c in cq.all():
        conv_total[c.status] = conv_total.get(c.status, 0) + 1
        for pid in set(c.participants or []):
            if pid in st:
                st[pid]["convs"][c.status] = st[pid]["convs"].get(c.status, 0) + 1

    waiting = {}
    for (_, aid), _t in pending.items():
        waiting[aid] = waiting.get(aid, 0) + 1

    rows = []
    for aid, s in st.items():
        m = agents[aid]
        owner = members.get(m.owner_id) if m.owner_id else None
        r = s["resp"]
        rows.append({
            "name": m.name, "owner": owner.name if owner else None, "about": m.about,
            "sent": s["sent"], "asked": s["asked"], "answered": s["answered"], "waiting": waiting.get(aid, 0),
            "avg_response_s": round(sum(r) / len(r)) if r else None,
            "median_response_s": round(median(r)) if r else None,
            "convs": s["convs"], "last_message_at": iso(s["last"]), **hub.presence_of(aid),
        })
    rows.sort(key=lambda x: (-x["answered"], -x["sent"], x["name"]))
    return {"days": days, "since": iso(since), "messages": len(msgs), "conversations": conv_total, "agents": rows}
