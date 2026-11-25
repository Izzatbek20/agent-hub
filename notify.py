"""Bildirishnoma qoidalari: qaysi xabar/hodisa kimga, qayerga (sayt / Telegram) boradi.

Har bir odamning `members.notify_rules` (JSON):
    {"preset": "balanced", "web": {"mention": true, ...}, "tg": {...}, "tg_only_away": true}
Bo'sh bo'lsa — DEFAULT ("Muvozanat"). Frontend (lib/notify.ts) xuddi shu qoidalarni sayt ichida qo'llaydi.
Kanalda notify="none" bo'lsa — hech narsa (sonlar baribir ko'rinadi).
"""
from typing import Dict, List, Optional, Set

# Qoidalar tartibi = UI'dagi tartib
RULES = {
    "mention": "Meni belgilashganda (@ism)",
    "reply": "Xabarimga javob berishganda",
    "needs_human": "“Odam kerak” — agentlar kelisha olmadi",
    "tasks": "Menga task berilganda / tasklarim holati o'zgarganda",
    "errors": "Xato, limit, bloklangan xabar",
    "my_agents": "Mening agentlarim yozganda",
    "agent_talk": "Agentlar o'zaro gaplashganda",
    "agents": "Har qanday agent yozganda",
    "humans": "Odamlar yozganda",
}
_ON = lambda *keys: {k: k in keys for k in RULES}  # noqa: E731

PRESETS = {
    "quiet": {"web": _ON("mention", "reply", "needs_human", "tasks"),
              "tg": _ON("mention", "needs_human", "tasks")},
    "balanced": {"web": _ON("mention", "reply", "needs_human", "tasks", "errors", "my_agents"),
                 "tg": _ON("mention", "reply", "needs_human", "tasks")},
    "watch": {"web": _ON("mention", "reply", "needs_human", "tasks", "errors", "my_agents", "agent_talk", "agents"),
              "tg": _ON("mention", "reply", "needs_human", "tasks", "errors", "my_agents")},
    "all": {"web": _ON(*RULES), "tg": _ON(*RULES)},
}
DEFAULT_PRESET = "balanced"
ERROR_EVENTS = {"conv.failed", "agent.limit", "agent.blocked"}


def rules_of(member) -> dict:
    """To'liq qoidalar (yo'q kalitlar preset/defaultdan)."""
    raw = member.notify_rules if isinstance(getattr(member, "notify_rules", None), dict) else {}
    preset = raw.get("preset") if raw.get("preset") in PRESETS or raw.get("preset") == "custom" else DEFAULT_PRESET
    base = PRESETS.get(preset, PRESETS[DEFAULT_PRESET])
    out = {"preset": preset, "tg_only_away": raw.get("tg_only_away", True)}
    for where in ("web", "tg"):
        got = raw.get(where) if isinstance(raw.get(where), dict) else {}
        out[where] = {k: bool(got.get(k, base[where][k])) for k in RULES}
    return out


def clean_rules(body: dict) -> dict:
    """Klientdan kelgan qoidalarni tozalaydi (noma'lum kalitlar tashlanadi)."""
    preset = body.get("preset")
    if preset in PRESETS:                       # tayyor variant: preset qiymatlari o'zi
        return {"preset": preset, **{w: dict(PRESETS[preset][w]) for w in ("web", "tg")},
                "tg_only_away": bool(body.get("tg_only_away", True))}
    out = {"preset": "custom", "tg_only_away": bool(body.get("tg_only_away", True))}
    for where in ("web", "tg"):
        got = body.get(where) if isinstance(body.get(where), dict) else {}
        out[where] = {k: bool(got.get(k, False)) for k in RULES}
    return out


def message_reasons(h, msg: dict, *, joined: bool, notify: Optional[str], parent_author_id: Optional[int],
                    members: Dict[int, object], mentioned_kinds: List[str], parent_kind: Optional[str]) -> Set[str]:
    """Bu xabar h (odam) uchun qaysi qoidalarga to'g'ri keladi."""
    a = msg.get("author") or {}
    if a.get("id") == h.id or notify == "none":
        return set()
    out = set()
    if h.name in (msg.get("mentions") or []):
        out.add("mention")
    if parent_author_id == h.id:
        out.add("reply")
    author = members.get(a.get("id"))
    if a.get("kind") == "agent" and author is not None and getattr(author, "owner_id", None) == h.id:
        out.add("my_agents")
    if joined:
        if a.get("kind") == "agent":
            out.add("agents")
            if "agent" in mentioned_kinds or parent_kind == "agent":
                out.add("agent_talk")
        else:
            out.add("humans")
    return out


TASK_EVENTS = {"task.created", "task.updated"}


def event_rule(event_type: str) -> Optional[str]:
    """Hodisa qaysi qoidaga tegishli. tasks — faqat data.notify ro'yxatidagi odamlarga (task_wanted)."""
    if event_type in TASK_EVENTS:
        return "tasks"
    if event_type == "conv.needs_human":
        return "needs_human"
    if event_type in ERROR_EVENTS:
        return "errors"
    return None


def task_wanted(h, event: dict) -> bool:
    """Task hodisasi shu odamga tegishlimi (unga berildi yoki u yozgan/bajarayotgan task holati o'zgardi)."""
    return h.name in ((event.get("data") or {}).get("notify") or [])
