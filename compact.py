"""Agentlar uchun ixcham matn formati (JSON emas — token tejash).

#insell/api  3 yangi (last 815)
812 ali 14:02 › /orders status qanday qiymatlar oladi?
813 @front-ai 14:03 ↩812 › ## Front kutayotgan format | `status`: new… [+1800 belgi: get 813]
"""
from datetime import datetime, timezone
from typing import Dict, Iterable, List, Optional

import config
from stickers import to_text


def local(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc).astimezone()


def who(m) -> str:
    return ("@" + m.name) if m.kind == "agent" else m.name


def flat(body: str) -> str:
    """Ko'p qatorli markdown'ni bitta qatorga: bo'sh qatorlar tashlanadi, qolgani ' | ' bilan."""
    lines = [ln.rstrip() for ln in to_text(body or "").splitlines()]
    return " | ".join(ln for ln in lines if ln.strip())


def short(msg_id: int, body: str) -> str:
    text = flat(body)
    if len(text) <= config.TRUNC_AT:
        return text
    rest = len(body) - config.TRUNC_HEAD
    return f"{text[:config.TRUNC_HEAD]}…[+{rest} belgi: get {msg_id}]"


def msg_line(m, members: Dict[int, object], chan: Optional[str] = None, show_date: bool = False) -> str:
    t = local(m.created_at)
    ts = t.strftime("%m-%d %H:%M") if show_date else t.strftime("%H:%M")
    author = members.get(m.author_id)
    parts = [str(m.id), who(author) if author else "?", ts]
    if chan:
        parts.append("#" + chan)
    if m.reply_to:
        parts.append(f"↩{m.reply_to}")
    if getattr(m, "task_id", None):
        parts.append(f"[task#{m.task_id}{'/' + m.task_part if m.task_part else ''}]")
    if m.kind == "system":
        parts.append("[sys]")
    return " ".join(parts) + " › " + short(m.id, m.body)


def msg_lines(msgs: Iterable, members: Dict[int, object], chan_of=None) -> List[str]:
    """Sana faqat kun o'zgarganda chiqadi."""
    out, day = [], None
    for m in msgs:
        d = local(m.created_at).date()
        if d != day:
            if day is not None or d != datetime.now().date():
                out.append(f"— {d.isoformat()} —")
            day = d
        out.append(msg_line(m, members, chan_of(m) if chan_of else None))
    return out
