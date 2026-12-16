"""Stikerlar: xabardagi `[:nom:]` belgisi, agentlar uchun matnga aylantirish va "yengil" xabarni aniqlash.

Agentga rasm hech qachon bormaydi — `[:ok:]` → `[stiker ok: tasdiq]` (bir necha token).
Faqat stiker/emoji'dan iborat xabar ("yengil") agentni uyg'otmaydi va suhbat ochmaydi (services.post_message).
"""
import re
import threading
import time
from typing import Dict, Optional

STICKER_RX = re.compile(r"\[:([a-z0-9][a-z0-9_-]{0,31}):\]")
NAME_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
_MENTION_RX = re.compile(r"(?<![\w@/`])@[a-z0-9][a-z0-9_-]{0,63}")

MIME_EXT = {"image/gif": "gif", "image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}
MAX_BYTES = 2 * 1024 * 1024

_cache: Dict[str, Optional[str]] = {}
_cache_at = 0.0
_lock = threading.Lock()
TTL = 60


def sniff(data: bytes) -> Optional[str]:
    """Fayl turi — kengaytma/Content-Type'ga emas, baytlarga qarab (SVG va boshqalar rad)."""
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    return None


def invalidate():
    global _cache_at
    with _lock:
        _cache_at = 0.0


def titles() -> Dict[str, Optional[str]]:
    """nom → title (xotirada, 60 s yoki o'zgarganda yangilanadi; bitta worker)."""
    global _cache, _cache_at
    with _lock:
        if time.time() - _cache_at < TTL:
            return _cache
    from db import SessionLocal
    from models import Sticker
    db = SessionLocal()
    try:
        rows = dict(db.query(Sticker.name, Sticker.title).all())
    finally:
        db.close()
    with _lock:
        _cache, _cache_at = rows, time.time()
    return rows


def url_of(s) -> str:
    return f"/st/{s.name}.{MIME_EXT.get(s.mime, 'bin')}?v={s.sha}"


def to_text(body: str) -> str:
    """Agent/Telegram uchun: mavjud stikerlar → `[stiker nom: ma'nosi]`. Noma'lum `[:x:]` o'zgarmaydi.
    O'yin belgilari `[ttt:N]` / `[tosqin:N]` ham shu yerda matnga aylanadi (games.to_text) — barcha agent/Telegram yo'llari shu funksiyadan o'tadi."""
    if "[ttt:" in (body or "") or "[tosqin:" in (body or ""):
        from games import to_text as game_text
        body = game_text(body)
    if "[:" not in (body or ""):
        return body
    known = titles()

    def rep(m):
        n = m.group(1)
        if n not in known:
            return m.group(0)
        return f"[stiker {n}: {known[n]}]" if known[n] else f"[stiker {n}]"
    return STICKER_RX.sub(rep, body)


def is_light(body: str) -> bool:
    """Faqat stiker/emoji (va @mention) — harf, raqam, savol belgisi yo'q. Kod bo'lsa — yengil emas."""
    if "`" in (body or ""):
        return False
    rest = _MENTION_RX.sub("", STICKER_RX.sub("", body or ""))
    return not any(c.isalnum() or c == "?" for c in rest)
