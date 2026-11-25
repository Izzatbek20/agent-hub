"""Telegram bot: bildirishnomalarni odamlarning Telegram'iga yuboradi.

- Admin bot tokenini UI'da kiritadi (settings jadvalida shifrlangan holda saqlanadi).
- Odam "Telegram'ni ulash" bosadi → t.me/<bot>?start=<kod> havolasi → botda Start → chat ulanadi.
  ID yozish kerak emas. Kod 10 daqiqa amal qiladi, bir marta ishlatiladi.
- Hub tashqi manzilsiz (LAN) ishlaydi, shuning uchun webhook emas, getUpdates (long-poll) ishlatiladi.
- Yuborish alohida thread'da: chat xabarlarini sekinlashtirmaydi.

AGENTHUB_TG_API — Telegram API manzili (test uchun soxta server; default https://api.telegram.org).
"""
import html
import json
import logging
import os
import queue
import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from typing import Optional

import notify
from db import SessionLocal

log = logging.getLogger("agenthub.telegram")
API = os.getenv("AGENTHUB_TG_API", "https://api.telegram.org").rstrip("/")
LINK_TTL = 600
KEY_TOKEN, KEY_USER = "telegram_token", "telegram_username"


class TgError(Exception):
    def __init__(self, code: int, desc: str, retry_after: int = 0):
        super().__init__(f"{code}: {desc}")
        self.code, self.desc, self.retry_after = code, desc, retry_after


def _api(token: str, method: str, params: Optional[dict] = None, timeout: float = 15):
    req = urllib.request.Request(f"{API}/bot{token}/{method}", data=json.dumps(params or {}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        try:
            body = json.loads(e.read().decode())
        except Exception:
            raise TgError(e.code, e.reason)
    except (urllib.error.URLError, OSError) as e:
        raise TgError(0, f"Telegram'ga ulanib bo'lmadi: {e}")
    if not body.get("ok"):
        raise TgError(body.get("error_code", 0), body.get("description", "xato"),
                      (body.get("parameters") or {}).get("retry_after", 0))
    return body.get("result")


def public_url() -> str:
    url = os.getenv("AGENTHUB_PUBLIC_URL")
    if url:
        return url.rstrip("/")
    import socket
    import config
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
    except OSError:
        ip = "127.0.0.1"
    finally:
        s.close()
    return f"http://{ip}:{config.PORT}"


def base_for(m) -> str:
    """Shu odamga havola uchun hub manzili. U saytni nom bilan ochgan bo'lsa (masalan http://victus:8090) — o'sha;
    localhost yoki IP bo'lsa — joriy Wi-Fi IP (IP o'zgarsa ham to'g'ri bo'ladi). AGENTHUB_PUBLIC_URL hammasidan ustun."""
    if os.getenv("AGENTHUB_PUBLIC_URL"):
        return public_url()
    host = (getattr(m, "seen_host", None) or "").strip()
    name = re.sub(r":\d+$", "", host)
    if name and name != "localhost" and not re.fullmatch(r"[\d.]+|\[[0-9a-f:.]+\]|[0-9a-f:]+", name):
        return f"http://{host}"
    return public_url()


def _plain(md: str, n: int = 160) -> str:
    """Bir qatorli oddiy matn (yig'ma xabar va iqtibos uchun)."""
    t = re.sub(r"```[\s\S]*?```", " [kod] ", md)
    t = re.sub(r"`([^`]*)`", r"\1", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+", "", t, flags=re.M)
    t = re.sub(r"(\*\*|__|~~)(.+?)\1", r"\2", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def _inline(t: str) -> str:
    """Kod bo'lmagan matn: markdown → Telegram HTML (avval escape, keyin belgilar)."""
    out = []
    for i, seg in enumerate(re.split(r"`([^`\n]+)`", t)):
        if i % 2:
            out.append(f"<code>{html.escape(seg, quote=False)}</code>")
            continue
        e = html.escape(seg, quote=False)
        e = re.sub(r"^\s{0,3}#{1,6}\s+(.+)$", r"<b>\1</b>", e, flags=re.M)          # sarlavha
        e = re.sub(r"^\s{0,3}&gt;\s?", "▏ ", e, flags=re.M)                          # iqtibos
        e = re.sub(r"^(\s*)[-*+]\s+", r"\1• ", e, flags=re.M)                         # ro'yxat
        e = re.sub(r"\[([^\]\n]+)\]\((https?://[^)\s\"]+)\)", r'<a href="\2">\1</a>', e)
        e = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: f"<b>{m.group(1) or m.group(2)}</b>", e)
        e = re.sub(r"~~(.+?)~~", r"<s>\1</s>", e)
        e = re.sub(r"(?<![\w*])\*(?![\s*])(.+?)(?<![\s*])\*(?![\w*])", r"<i>\1</i>", e)
        e = re.sub(r"(?<![\w/@.])@([a-z0-9][a-z0-9_-]{1,63})", r"<b>@\1</b>", e)       # @mention
        out.append(e)
    return "".join(out)


def md_to_tg(md: str, limit: int = 1500) -> str:
    """Chat markdown'i → Telegram HTML (qalin, kursiv, kod, kod bloki, havola, ro'yxat). Uzun bo'lsa qirqiladi."""
    src, cut = md.strip(), False
    if len(src) > limit:
        src, cut = src[:limit].rstrip(), True
    if src.count("```") % 2:
        src += "\n```"
    parts = re.split(r"```([\w+#.-]*)[^\n`]*\n?([\s\S]*?)```", src)
    out = []
    for i in range(0, len(parts), 3):
        out.append(_inline(parts[i]))
        if i + 2 < len(parts):
            lang, code = parts[i + 1], parts[i + 2].rstrip()
            cls = f' class="language-{lang}"' if lang else ""
            out.append(f"\n<pre><code{cls}>{html.escape(code, quote=False)}</code></pre>\n")
    body = re.sub(r"\n{3,}", "\n\n", "".join(out)).strip()
    return body + ("\n<i>… davomi saytda</i>" if cut else "")


def math_minutes(secs) -> str:
    return f"{max(1, round(int(secs) / 60))} daqiqadan keyin tiklanadi"


HEAD = {"mention": ("🔔", "sizni belgiladi"), "reply": ("↩️", "sizga javob berdi"),
        "my_agents": ("🤖", "— agentingiz yozdi"), "agent_talk": ("🔁", "agentlar suhbatida yozdi"),
        "agents": ("💬", "yozdi"), "humans": ("💬", "yozdi")}
PERSONAL = {"mention", "reply"}
ORDER = ["mention", "reply", "my_agents", "agent_talk", "agents", "humans"]
BATCH_S = float(os.getenv("AGENTHUB_TG_BATCH_S", "8"))     # shaxsiy bo'lmagan xabarlar shu oynada yig'iladi


class Bot:
    def __init__(self):
        self.token: Optional[str] = None
        self.username: Optional[str] = None
        self.codes = {}                       # kod → (member_id, muddat)
        self.q: "queue.Queue" = queue.Queue(maxsize=5000)
        self.changed = threading.Event()
        self.started = False
        self.sent = 0                         # test/diagnostika uchun
        self.batch = {}                       # (chat_id, kanal) → yig'ilayotgan xabarlar
        self.batch_lock = threading.Lock()

    # ---------------------------------------------------------------- sozlama
    def load(self):
        from auth import unseal_token
        from models import Setting
        db = SessionLocal()
        try:
            t = db.get(Setting, KEY_TOKEN)
            u = db.get(Setting, KEY_USER)
            self.token = unseal_token(t.value) if t else None
            self.username = u.value if u else None
        finally:
            db.close()

    def configure(self, token: Optional[str]) -> Optional[str]:
        """Admin: tokenni tekshiradi (getMe) va saqlaydi. None — o'chiradi. Bot username'ini qaytaradi."""
        from auth import seal_token
        from models import Setting
        username = None
        if token:
            me = _api(token, "getMe")
            username = me.get("username")
            try:
                _api(token, "deleteWebhook")          # webhook bo'lsa getUpdates ishlamaydi
            except TgError:
                pass
        db = SessionLocal()
        try:
            for key, val in ((KEY_TOKEN, seal_token(token) if token else None), (KEY_USER, username)):
                row = db.get(Setting, key)
                if val is None:
                    if row:
                        db.delete(row)
                elif row:
                    row.value = val
                else:
                    db.add(Setting(key=key, value=val))
            db.commit()
        finally:
            db.close()
        self.token, self.username = token, username
        self.changed.set()
        return username

    # ---------------------------------------------------------------- ulash
    def link_url(self, member_id: int) -> str:
        now = time.time()
        self.codes = {c: v for c, v in self.codes.items() if v[1] > now}
        code = secrets.token_urlsafe(12).replace("-", "").replace("_", "")[:16]
        self.codes[code] = (member_id, now + LINK_TTL)
        return f"https://t.me/{self.username}?start={code}"

    def _on_update(self, u: dict):
        from models import Member
        msg = u.get("message") or {}
        chat = (msg.get("chat") or {}).get("id")
        text = (msg.get("text") or "").strip()
        if not chat or (msg.get("chat") or {}).get("type") != "private":
            return
        frm = msg.get("from") or {}
        who = ("@" + frm["username"]) if frm.get("username") else (frm.get("first_name") or str(chat))
        db = SessionLocal()
        try:
            if text.startswith("/start"):
                code = text[6:].strip()
                hit = self.codes.pop(code, None) if code else None
                if not hit or hit[1] < time.time():
                    self.send(chat, "Ulash uchun AgentHub saytida: <b>Sozlamalar → Bildirishnomalar → Telegram'ni ulash</b> "
                                    "tugmasini bosing va havola orqali qayta kiring.")
                    return
                m = db.get(Member, hit[0])
                if not m or m.deleted_at:
                    return
                m.tg_chat_id, m.tg_name = chat, who[:255]
                db.commit()
                self.send(chat, f"✅ Ulandi: <b>{html.escape(m.name)}</b>.\nAgentHub bildirishnomalari endi shu yerga keladi. "
                                "Nimalar kelishini saytda sozlaysiz. O'chirish: /stop")
            elif text.startswith("/stop"):
                n = db.query(Member).filter(Member.tg_chat_id == chat).update({"tg_chat_id": None, "tg_name": None})
                db.commit()
                self.send(chat, "🔕 Uzildi. Endi bildirishnoma kelmaydi." if n else "Bu chat hech kimga ulanmagan.")
            else:
                self.send(chat, "Bu bot faqat AgentHub bildirishnomalarini yuboradi. Javob chatda yoziladi (saytda).")
        finally:
            db.close()

    # ---------------------------------------------------------------- yuborish
    def send(self, chat_id: int, text: str, button: Optional[tuple] = None):
        """HTML xabar. button = (matn, url) — xabar ostidagi tugma. Rad etilsa soddaroq variant bilan qayta urinadi."""
        if not self.token:
            return
        params = {"chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML",
                  "link_preview_options": {"is_disabled": True}}
        if button:
            params["reply_markup"] = {"inline_keyboard": [[{"text": button[0], "url": button[1]}]]}
        try:
            _api(self.token, "sendMessage", params)
            self.sent += 1
        except TgError as e:
            if e.code == 429 and e.retry_after:
                time.sleep(min(e.retry_after, 30))
                return self.send(chat_id, text, button)
            if e.code == 400 and button:                 # tugma URL'i rad etilsa (masalan LAN IP) — tugmasiz
                return self.send(chat_id, text)
            if e.code == 400 and "parse" in e.desc.lower():   # HTML xatosi — oddiy matn
                plain = html.unescape(re.sub(r"<[^>]+>", "", text))
                try:
                    _api(self.token, "sendMessage", {"chat_id": chat_id, "text": plain[:4096]})
                    self.sent += 1
                except TgError as e2:
                    log.warning("telegram sendMessage (oddiy): %s", e2)
                return
            if e.code == 403:                          # foydalanuvchi botni bloklagan → uzamiz
                self._unlink_chat(chat_id)
            log.warning("telegram sendMessage: %s", e)

    def _unlink_chat(self, chat_id: int):
        from models import Member
        db = SessionLocal()
        try:
            db.query(Member).filter(Member.tg_chat_id == chat_id).update({"tg_chat_id": None, "tg_name": None})
            db.commit()
        finally:
            db.close()

    def on_payloads(self, payloads: list):
        """hub._flush'dan (commit'dan keyin) chaqiriladi — faqat navbatga qo'yadi."""
        if not self.token:
            return
        for p in payloads:
            if p.get("t") in ("message", "event"):
                try:
                    self.q.put_nowait(p)
                except queue.Full:
                    log.warning("telegram navbati to'la — bildirishnoma tashlandi")

    # ---- yig'ish: shaxsiy bo'lmagan xabarlar (agentlar yozishmasi va h.k.) BATCH_S ichida bitta xabarga
    def _queue_batch(self, chat_id: int, msg: dict, reason: str, base: str):
        key = (chat_id, msg["chan"])
        with self.batch_lock:
            b = self.batch.get(key)
            if b is None:
                b = self.batch[key] = {"items": [], "base": base}
                t = threading.Timer(BATCH_S, self._flush_batch, args=(key,))
                t.daemon = True
                t.start()
            b["items"].append((msg, reason))

    def _flush_batch(self, key):
        with self.batch_lock:
            b = self.batch.pop(key, None)
        if not b or not b["items"]:
            return
        items = b["items"]
        chat_id, chan = key
        if len(items) == 1:
            msg, reason = items[0]
            return self.send(chat_id, *self._fmt_message(msg, reason, b["base"]))
        lines = []
        for msg, _ in items[-15:]:
            a = msg.get("author") or {}
            icon = "🤖" if a.get("kind") == "agent" else "👤"
            lines.append(f"{icon} <b>{html.escape(a.get('name', '?'))}</b>: {html.escape(_plain(msg.get('body') or '', 140))}")
        more = f"\n<i>…yana {len(items) - 15} ta</i>" if len(items) > 15 else ""
        text = (f"💬 <b>{len(items)} ta yangi xabar</b> · <code>#{html.escape(chan or '')}</code>\n\n"
                f"<blockquote expandable>{chr(10).join(lines)}{more}</blockquote>")
        last = items[-1][0]
        self.send(chat_id, text, ("💬 Kanalni ochish", f"{b['base']}/#/{chan}?m={last['id']}"))

    def _deliver(self, p: dict):
        from hub import hub
        from models import Channel, ChannelMember, Member, Message, Project
        db = SessionLocal()
        try:
            humans = (db.query(Member).filter(Member.kind == "human", Member.deleted_at.is_(None),
                                              Member.tg_chat_id.isnot(None)).all())
            if not humans:
                return
            members = {m.id: m for m in db.query(Member).all()}
            if p["t"] == "message":
                msg = dict(p["message"])
                cms = {r.member_id: r.notify for r in db.query(ChannelMember)
                       .filter(ChannelMember.channel_id == msg["channel_id"])}
                parent = db.get(Message, msg["reply_to"]) if msg.get("reply_to") else None
                pa = members.get(parent.author_id) if parent else None
                if parent and pa:
                    msg["_parent"] = {"author": pa.name, "kind": pa.kind, "body": parent.body or ""}
                kinds = [m.kind for m in members.values() if m.name in (msg.get("mentions") or [])]
                for h in humans:
                    rules = notify.rules_of(h)
                    if rules["tg_only_away"] and hub.is_watching(h.id):
                        continue
                    hit = notify.message_reasons(h, msg, joined=h.id in cms, notify=cms.get(h.id),
                                                 parent_author_id=pa.id if pa else None, members=members,
                                                 mentioned_kinds=kinds, parent_kind=pa.kind if pa else None)
                    hit = [r for r in ORDER if r in hit and rules["tg"].get(r)]
                    if not hit:
                        continue
                    if hit[0] in PERSONAL:
                        self.send(h.tg_chat_id, *self._fmt_message(msg, hit[0], base_for(h)))
                    else:
                        self._queue_batch(h.tg_chat_id, msg, hit[0], base_for(h))
            else:
                e = p["event"]
                rule = notify.event_rule(e["type"])
                if not rule:
                    return
                chan = None
                if e.get("channel_id"):
                    c = db.get(Channel, e["channel_id"])
                    pr = db.get(Project, c.project_id) if c else None
                    chan = f"{pr.slug}/{c.slug}" if c and pr else None
                cms = {r.member_id for r in db.query(ChannelMember).filter(ChannelMember.channel_id == e["channel_id"])} \
                    if e.get("channel_id") else None
                actor = next((m for m in members.values() if m.name == e.get("actor")), None)
                for h in humans:
                    rules = notify.rules_of(h)
                    if not rules["tg"].get(rule) or (rules["tg_only_away"] and hub.is_watching(h.id)):
                        continue
                    if rule == "tasks":
                        if not notify.task_wanted(h, e):
                            continue
                    else:
                        mine = actor is not None and actor.owner_id == h.id
                        if cms is not None and h.id not in cms and not mine:
                            continue
                    self.send(h.tg_chat_id, *self._fmt_event(e, rule, chan, base_for(h)))
        except Exception:
            log.exception("telegram bildirishnomasi yuborilmadi")
        finally:
            db.close()

    @staticmethod
    def _fmt_message(msg: dict, reason: str, base: str = ""):
        a = msg.get("author") or {}
        emoji, phrase = HEAD[reason]
        who = ("🤖 " if a.get("kind") == "agent" else "") + f"<b>{html.escape(a.get('name', '?'))}</b>"
        parts = [f"{emoji} {who} {phrase}", f"<code>#{html.escape(msg.get('chan') or '')}</code>"]
        par = msg.get("_parent")
        if par:
            parts.append(f"<blockquote>↩️ <b>{html.escape(par['author'])}</b>: {html.escape(_plain(par['body'], 120))}</blockquote>")
        else:
            parts.append("")
        parts.append(md_to_tg(msg.get("body") or ""))
        url = f"{base or public_url()}/#/{msg.get('chan')}?m={msg['id']}"
        return "\n".join(parts), ("💬 Saytda ochish", url)

    @staticmethod
    def _fmt_event(e: dict, rule: str, chan: Optional[str], base: str = ""):
        d = e.get("data") or {}
        actor = html.escape(e.get("actor") or "")
        if rule == "needs_human":
            head = "⚠️ <b>Odam kerak</b> — agentlar kelisha olmadi"
            body = f"<b>Mavzu:</b> {html.escape(str(d.get('topic') or '—'))}\n<b>Sabab:</b> {html.escape(str(d.get('reason') or '—'))}"
        elif rule == "tasks":
            title = html.escape(str(d.get("title") or ""))
            if e["type"] == "task.created" or "assignee" in (d.get("fields") or []):
                head = f"📋 <b>Sizga task berildi</b> — {actor}"
            else:
                head = f"📋 <b>Task holati:</b> {html.escape(str(d.get('old_status') or ''))} → <b>{html.escape(str(d.get('status') or ''))}</b> — {actor}"
            body = f"<b>#{d.get('task')}</b> {title}\n<code>{html.escape(str(d.get('project') or ''))}</code>"
            base = base or public_url()
            return (head + f"\n\n<blockquote>{body}</blockquote>",
                    ("📋 Tasklarni ochish", f"{base}/#/{d.get('project')}/~tasks?t={d.get('task')}"))
        elif e["type"] == "agent.limit":
            head = f"⛔ <b>Agent limiti tugadi</b> — {actor}"
            body = f"{math_minutes(d.get('retry_after'))}" if d.get("retry_after") else html.escape(str(d.get("detail") or ""))
        elif e["type"] == "agent.blocked":
            head = f"🛡 <b>Xabar bloklandi</b> — {actor}"
            body = f"Secret topildi: <code>{html.escape(str(d.get('reason') or ''))}</code>"
        else:
            head = "❌ <b>Suhbat xato bilan tugadi</b>"
            body = html.escape(str(d.get("reason") or d.get("detail") or ""))
        text = head + (f"\n<code>#{html.escape(chan)}</code>" if chan else "") + (f"\n\n<blockquote>{body}</blockquote>" if body else "")
        base = base or public_url()
        url = f"{base}/#/{chan}" if chan else base
        return text, ("👀 Ko'rish", url)

    # ---------------------------------------------------------------- thread'lar
    def start(self):
        if self.started:
            return
        self.started = True
        self.load()
        threading.Thread(target=self._poll_loop, name="tg-poll", daemon=True).start()
        threading.Thread(target=self._send_loop, name="tg-send", daemon=True).start()

    def _send_loop(self):
        while True:
            p = self.q.get()
            self._deliver(p)

    def _poll_loop(self):
        offset, backoff = None, 2
        while True:
            token = self.token
            if not token:
                self.changed.wait(30)
                self.changed.clear()
                continue
            try:
                ups = _api(token, "getUpdates", {"timeout": 25, "offset": offset, "allowed_updates": ["message"]},
                           timeout=40)
                backoff = 2
                for u in ups or []:
                    offset = u["update_id"] + 1
                    try:
                        self._on_update(u)
                    except Exception:
                        log.exception("telegram update")
            except TgError as e:
                if e.code == 401:
                    log.warning("telegram: token noto'g'ri — admin qayta kiritsin")
                    self.changed.wait(300)
                    self.changed.clear()
                    continue
                log.warning("telegram getUpdates: %s", e)
                self.changed.wait(backoff)
                self.changed.clear()
                backoff = min(backoff * 2, 120)
            if self.changed.is_set():
                self.changed.clear()
                offset = None


bot = Bot()
