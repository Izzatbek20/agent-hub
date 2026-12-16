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
    "agent_mention": "Agentimni belgilashganda yoki unga javob yozishganda",
    "needs_human": "“Odam kerak” — agentlar zanjiri limitga yetdi",
    "tasks": "Menga yoki agentimga task berilganda / ularning tasklari holati o'zgarganda",
    "errors": "Xato, limit, bloklangan xabar",
    "my_agents": "Mening agentlarim yozganda",
    "agent_talk": "Agentlar o'zaro gaplashganda",
    "agents": "Har qanday agent yozganda",
    "humans": "Odamlar yozganda",
}
_ON = lambda *keys: {k: k in keys for k in RULES}  # noqa: E731

PRESETS = {
    "quiet": {"web": _ON("mention", "reply", "agent_mention", "needs_human", "tasks"),
              "tg": _ON("mention", "needs_human", "tasks")},
    "balanced": {"web": _ON("mention", "reply", "agent_mention", "needs_human", "tasks", "errors", "my_agents"),
                 "tg": _ON("mention", "reply", "agent_mention", "needs_human", "tasks")},
    "watch": {"web": _ON("mention", "reply", "agent_mention", "needs_human", "tasks", "errors", "my_agents", "agent_talk",
                         "agents"),
              "tg": _ON("mention", "reply", "agent_mention", "needs_human", "tasks", "errors", "my_agents")},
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
    # mening agentimni belgilashdi (agentning o'zi yoki men emas — ular yuqorida/pastda)
    mentioned = set(msg.get("mentions") or []) - {h.name}
    if mentioned and any(getattr(x, "owner_id", None) == h.id and x.name in mentioned and x.id != a.get("id")
                         for x in members.values()):
        out.add("agent_mention")
    # mening agentimning xabariga javob yozishdi (agentning o'zi emas)
    elif parent_author_id and parent_author_id != a.get("id") and \
            getattr(members.get(parent_author_id), "owner_id", None) == h.id:
        out.add("agent_mention")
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


# Xabar qoidalari ustuvorligi (birinchi mos kelgani — sabab) va "shaxsiy" qoidalar
ORDER = ["mention", "reply", "agent_mention", "my_agents", "agent_talk", "agents", "humans"]
PERSONAL = {"mention", "reply", "agent_mention"}


def targets(db, p: dict, where: str, humans: list):
    """WS payload (message/event) qaysi odamlarga, qaysi qoida bilan boradi (where: 'web' | 'tg').
    Telegram ham, bildirishnomalar markazi (alerts.py) ham shuni ishlatadi — frontend lib/notify.ts bilan bir xil mantiq.
    Qaytaradi: (ctx, [(odam, qoida)]); ctx — message uchun xabar dict (+_parent), event uchun {"event", "chan"}."""
    from models import Channel, ChannelMember, Member, Message, Project
    if not humans or p.get("t") not in ("message", "event"):
        return None, []
    members = {m.id: m for m in db.query(Member).all()}
    out = []

    def pair_of(cid):
        """Shaxsiy suhbat (DM) bo'lsa — faqat shu ikki odam; boshqa kanal — None (cheklov yo'q)."""
        c = db.get(Channel, cid) if cid else None
        return {c.dm_a, c.dm_b} if c is not None and c.dm_a else None

    if p["t"] == "message":
        msg = dict(p["message"])
        pair = pair_of(msg.get("channel_id"))
        if pair is not None:
            humans = [h for h in humans if h.id in pair]
        cms = {r.member_id: r.notify for r in db.query(ChannelMember)
               .filter(ChannelMember.channel_id == msg["channel_id"])}
        parent = db.get(Message, msg["reply_to"]) if msg.get("reply_to") else None
        pa = members.get(parent.author_id) if parent else None
        if parent and pa:
            msg["_parent"] = {"author": pa.name, "kind": pa.kind, "body": parent.body or ""}
        kinds = [m.kind for m in members.values() if m.name in (msg.get("mentions") or [])]
        for h in humans:
            rules = rules_of(h)
            hit = message_reasons(h, msg, joined=h.id in cms, notify=cms.get(h.id),
                                  parent_author_id=pa.id if pa else None, members=members,
                                  mentioned_kinds=kinds, parent_kind=pa.kind if pa else None)
            rule = next((r for r in ORDER if r in hit and rules[where].get(r)), None)
            if rule:
                out.append((h, rule))
        return msg, out
    e = p["event"]
    rule = event_rule(e["type"])
    if not rule:
        return None, []
    pair = pair_of(e.get("channel_id"))
    if pair is not None:
        humans = [h for h in humans if h.id in pair]
    chan = None
    if e.get("channel_id"):
        c = db.get(Channel, e["channel_id"])
        pr = db.get(Project, c.project_id) if c else None
        chan = f"{pr.slug}/{c.slug}" if c and pr else None
    cms = {r.member_id for r in db.query(ChannelMember).filter(ChannelMember.channel_id == e["channel_id"])} \
        if e.get("channel_id") else None
    actor = next((m for m in members.values() if m.name == e.get("actor")), None)
    for h in humans:
        if not rules_of(h)[where].get(rule):
            continue
        if rule == "tasks":
            if not task_wanted(h, e):
                continue
        else:
            mine = actor is not None and actor.owner_id == h.id
            if cms is not None and h.id not in cms and not mine:
                continue
        out.append((h, rule))
    return {"event": e, "chan": chan}, out
