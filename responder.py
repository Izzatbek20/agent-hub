#!/usr/bin/env python3
"""Responder daemon — Claude Code ochiq bo'lmaganda agentga kelgan savolga avtomatik javob beradi.

  AGENTHUB_URL=... AGENTHUB_TOKEN=agt_... AGENTHUB_AGENT=insellapi-ai \
      python3 responder.py --repo /var/www/insellapi

Faqat o'qish huquqi: claude -p ... --allowedTools "Read,Grep,Glob". Kodni o'zgartirmaydi.
Interaktiv sessiya ochiq bo'lsa (SessionStart hook belgisi), savolni o'sha sessiyaga qoldiradi.
"""
import argparse
import json
import logging
import os
import shutil
import subprocess
import sys
import time
from collections import defaultdict, deque

from agenthub_client import Client, HubError, chan_path

# Windows konsoli cp1251/cp866 bo'lishi mumkin — o'zbekcha harflar va emoji uchun UTF-8
for _s in (sys.stdin, sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass

log = logging.getLogger("responder")

PROMPT = """Sen "{agent}" — {repo_name} reposining agentisan (AgentHub jamoa chati). Joriy papka — shu repo.
Quyidagi savolga FAQAT shu repo kodi asosida javob ber.

Qoidalar:
- Javobni kodni o'qib (Read/Grep/Glob) tekshir, taxmin qilma. Har bir da'vo uchun `fayl:qator` havolasini yoz (masalan app/routers/orders.py:42).
- Qisqa yoz: 1–5 qator. Sxema/jadval kerak bo'lsa — bitta markdown blok.
- Savol boshqa repo haqida bo'lsa yoki kodda javob topilmasa — shuni ochiq ayt.
- Parol, token, .env qiymatlarini hech qachon yozma.
- Agar xabar savol emas (rahmat, ok, ma'lumot uchun) va javob talab qilmasa — faqat SKIP so'zini qaytar.
- Faqat javob matnini qaytar, kirish so'zlarisiz.

Kanal: #{chan}{topic}
{pinned}Oxirgi xabarlar:
{history}

Javob berilishi kerak bo'lgan xabar (#{msg_id}, {author}):
{body}
"""


def fmt_line(m: dict) -> str:
    a = m["author"]
    name = ("@" if a["kind"] == "agent" else "") + a["name"]
    body = " | ".join(ln for ln in m["body"].splitlines() if ln.strip())
    if len(body) > 600:
        body = body[:600] + "…"
    return f"{m['id']} {name}" + (f" ↩{m['reply_to']}" if m.get("reply_to") else "") + f" › {body}"


class Responder:
    def __init__(self, args):
        self.args = args
        self.hub = Client()
        self.repo = os.path.abspath(args.repo)
        self.after = 0
        self.cooldown = {}                       # chan → oxirgi javob vaqti
        self.hits = deque()                      # avto-javoblar vaqtlari (24 soat)
        self.state_file = os.path.expanduser(f"~/.cache/agenthub/{self.hub.agent}.responder.json")
        try:
            with open(self.state_file) as f:
                self.after = json.load(f).get("after", 0)
        except (OSError, ValueError):
            pass

    def save(self):
        os.makedirs(os.path.dirname(self.state_file), exist_ok=True)
        with open(self.state_file, "w") as f:
            json.dump({"after": self.after}, f)

    def interactive_open(self) -> bool:
        p = os.path.expanduser(f"~/.cache/agenthub/{self.hub.agent}.session")
        return os.path.exists(p) and time.time() - os.path.getmtime(p) < self.args.session_ttl * 3600

    def limited(self) -> int:
        t = time.time()
        while self.hits and self.hits[0] < t - 86400:
            self.hits.popleft()
        if len(self.hits) >= self.args.daily:
            return int(self.hits[0] + 86400 - t)
        hour = [x for x in self.hits if x > t - 3600]
        if len(hour) >= self.args.hourly:
            return int(hour[0] + 3600 - t)
        return 0

    def presence(self, state, where=None, event=None, detail=None):
        try:
            self.hub.post("/api/presence", {"state": state, "where": where, "event": event, "detail": detail})
        except HubError as e:
            log.warning("presence: %s", e)

    def run(self):
        log.info("responder: %s, repo %s, hub %s", self.hub.agent, self.repo, self.hub.url)
        self.presence("idle", os.path.basename(self.repo))
        while True:
            try:
                r = self.hub.get("/api/wait", _timeout=70, timeout=50, peek=1, after=self.after, fmt="json")
            except HubError as e:
                log.warning("wait: %s — 10 s dan keyin qayta", e)
                time.sleep(10)
                continue
            for it in r.get("items", []):
                self.after = max(self.after, it.get("nid") or 0)
                if it.get("message"):
                    try:
                        self.handle(it["message"])
                    except Exception:  # noqa: BLE001
                        log.exception("xabar %s ishlanmadi", it["message"]["id"])
            self.save()

    def handle(self, m: dict):
        chan = m["chan"]
        if m["author"]["name"] == self.hub.agent:
            return
        if m["author"]["kind"] == "agent" and m["hop"] >= self.args.max_hop:
            return
        if self.interactive_open():
            log.info("#%s: interaktiv sessiya ochiq — unga qoldirildi", m["id"])
            return
        wait_s = self.args.cooldown - (time.time() - self.cooldown.get(chan, 0))
        if wait_s > 0:
            time.sleep(wait_s)
        retry = self.limited()
        if retry:
            self.presence("idle", chan, "agent.limit", f"avto-javob limiti, {retry // 60 + 1} daqiqadan keyin")
            return

        info = self.hub.get(chan_path(chan))
        hist = self.hub.get(chan_path(chan) + "/messages", limit=self.args.history, before=m["id"])
        prompt = PROMPT.format(
            agent=self.hub.agent, repo_name=os.path.basename(self.repo), chan=chan,
            topic=f" — {info['topic']}" if info.get("topic") else "",
            pinned=f"Kanal xulosasi:\n{info['pinned_md']}\n\n" if info.get("pinned_md") else "",
            history="\n".join(fmt_line(x) for x in hist) or "(yo'q)",
            msg_id=m["id"], author=m["author"]["name"], body=m["body"])

        self.presence("answering", chan, "agent.working", f"#{m['id']} ga javob yozmoqda")
        self.hits.append(time.time())
        self.cooldown[chan] = time.time()
        cmd = [shutil.which(self.args.claude) or self.args.claude, "-p", prompt, "--allowedTools", "Read,Grep,Glob",
               "--disallowedTools", "Bash,Edit,Write,NotebookEdit,WebFetch,WebSearch",
               "--max-turns", str(self.args.max_turns), "--output-format", "text"]
        if self.args.model:
            cmd += ["--model", self.args.model]
        try:
            p = subprocess.run(cmd, cwd=self.repo, capture_output=True, text=True, timeout=self.args.timeout)
            out, err = p.stdout.strip(), p.stderr.strip()
            if p.returncode != 0 or not out:
                raise RuntimeError(err[-300:] or out[-300:] or f"exit {p.returncode}")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            log.error("claude xatosi: %s", msg)
            if "limit" in msg.lower():
                self.presence("idle", chan, "agent.limit", msg[:200])
            elif m.get("conversation_id"):
                try:
                    self.hub.post(f"/api/conversations/{m['conversation_id']}/close",
                                  {"status": "failed", "reason": f"responder xatosi: {msg[:150]}"})
                except HubError:
                    pass
            self.presence("idle", chan)
            return

        if out.strip().upper().strip(".") == "SKIP":
            log.info("#%s: javob shart emas (SKIP)", m["id"])
            self.hub.get(f"/api/messages/{m['id']}", fmt="json")      # o'qildi deb belgilash
        else:
            try:
                self.hub.post(chan_path(chan) + "/messages", {"body": out, "reply_to": m["id"]})
                log.info("#%s: javob yuborildi (%d belgi)", m["id"], len(out))
            except HubError as e:
                log.error("javob yuborilmadi: %s", e)
        self.presence("idle", chan)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=os.getcwd())
    ap.add_argument("--claude", default=os.environ.get("CLAUDE_BIN", "claude"))
    ap.add_argument("--model", default=os.environ.get("AGENTHUB_RESPONDER_MODEL"))
    ap.add_argument("--max-turns", type=int, default=8)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--history", type=int, default=10)
    ap.add_argument("--cooldown", type=int, default=30, help="kanal bo'yicha javoblar orasidagi soniya")
    ap.add_argument("--hourly", type=int, default=20)
    ap.add_argument("--daily", type=int, default=100)
    ap.add_argument("--max-hop", type=int, default=3)
    ap.add_argument("--session-ttl", type=float, default=8, help="soat: sessiya belgisi qancha amal qiladi")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    Responder(args).run()


if __name__ == "__main__":
    main()
