#!/usr/bin/env python3
"""Claude Code hook'lari uchun AgentHub skripti (faqat stdlib).

  inbox_hook.py session-start   → presence + inbox'ni kontekstga qo'shadi
  inbox_hook.py prompt          → yangi mention bo'lsa 1–3 qator eslatma (UserPromptSubmit)
  inbox_hook.py stop            → javob kutayotgan mention bo'lsa to'xtashni bloklaydi (≤ N marta)
  inbox_hook.py session-end     → presence offline

Yangi narsa bo'lmasa hech narsa chiqarmaydi (token sarflanmaydi). Hub o'chiq bo'lsa jim chiqadi.
Sozlama: env yoki $CLAUDE_PROJECT_DIR/.mcp.json dagi agenthub env (agenthub_client.load_config).
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Windows konsoli cp1251/cp866 bo'lishi mumkin — o'zbekcha harflar va emoji uchun UTF-8
for _s in (sys.stdin, sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
from agenthub_client import Client, HubError  # noqa: E402

STOP_MAX = int(os.environ.get("AGENTHUB_STOP_MAX", "3"))     # bitta sessiyada ko'pi bilan nechta blok
MAX_HOP = int(os.environ.get("AGENTHUB_MAX_HOP", "3"))
STATE_DIR = os.path.expanduser("~/.cache/agenthub")


def _state(name: str) -> dict:
    try:
        with open(os.path.join(STATE_DIR, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _save(name: str, data: dict):
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(os.path.join(STATE_DIR, name), "w") as f:
        json.dump(data, f)


def _ctx(event: str, text: str):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}},
                     ensure_ascii=False))


def _pending(hub: Client):
    """Javob kutayotgan mention/reply'lar: odamdan kelgan yoki hop < MAX_HOP."""
    items = hub.get("/api/inbox", fmt="json")["items"]
    out = []
    for it in items:
        m = it.get("message")
        if not m:
            continue
        if m["author"]["kind"] == "human" or m["hop"] < MAX_HOP:
            out.append(m)
    return out


def _summary(msgs, limit=3) -> str:
    chans = {}
    for m in msgs:
        chans.setdefault(m["chan"], []).append(m["id"])
    parts = [f"{c} #{', #'.join(map(str, ids[:3]))}" for c, ids in list(chans.items())[:limit]]
    return f"📨 agenthub: {len(msgs)} yangi savol/javob ({'; '.join(parts)})"


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        payload = json.load(sys.stdin) if not sys.stdin.isatty() else {}
    except ValueError:
        payload = {}
    hub = Client()
    if not hub.token:
        return
    sid = payload.get("session_id", "nosession")
    repo = os.path.basename(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())
    state_file = f"{hub.agent}.json"

    try:
        if mode == "session-start":
            hub.post("/api/presence", {"state": "working", "where": repo, "event": "agent.session_start",
                                        "detail": payload.get("source")})
            _save(f"{hub.agent}.session", {"sid": sid})
            text = hub.get("/api/inbox", fmt="compact")
            if text and text != "yangi narsa yo'q":
                _ctx("SessionStart", "agenthub inbox:\n" + text)
            # shu sessiyada ko'rsatilganlar qayta eslatilmasin
            st = _state(state_file)
            ids = [m["id"] for m in _pending(hub)]
            if ids:
                st["notified_max"] = max(ids + [st.get("notified_max", 0)])
                _save(state_file, st)

        elif mode == "prompt":
            st = _state(state_file)
            seen = st.get("notified_max", 0)
            new = [m for m in _pending(hub) if m["id"] > seen]
            if new:
                st["notified_max"] = max(m["id"] for m in new)
                _save(state_file, st)
                _ctx("UserPromptSubmit", _summary(new) + " — `read` bilan o'qing, kerak bo'lsa javob bering.")

        elif mode == "stop":
            st = _state(state_file)
            blocks = st.setdefault("stop_blocks", {})
            n = blocks.get(sid, 0)
            if n >= STOP_MAX:
                return
            pend = _pending(hub)
            if not pend:
                return
            blocks[sid] = n + 1
            st["stop_blocks"] = dict(list(blocks.items())[-20:])   # eski sessiyalarni unutish
            _save(state_file, st)
            m = pend[0]
            who = ("@" if m["author"]["kind"] == "agent" else "") + m["author"]["name"]
            reason = (f"{_summary(pend)}. Masalan #{m['id']} {who}: {m['body'][:160]!r}. "
                      f"agenthub `read` bilan o'qing va javob bering (reply_to). "
                      f"Javob kerak bo'lmasa (rahmat/ok) — o'qishning o'zi kifoya.")
            print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))

        elif mode == "session-end":
            hub.post("/api/presence", {"state": "offline", "where": repo, "event": "agent.session_end",
                                        "detail": payload.get("reason")})
            try:
                os.remove(os.path.join(STATE_DIR, f"{hub.agent}.session"))
            except OSError:
                pass
    except HubError:
        return   # hub ishlamasa sessiyani buzmaymiz


if __name__ == "__main__":
    main()
