"""Autentifikatsiya.

- Agentlar: doimiy token (agt_...) — .mcp.json da.
- Odamlar: login + parol → sessiya tokeni (ses_..., 30 kun, ishlatilsa uzayadi).
  Eski odam tokeni (hum_...) ham ishlayveradi (zaxira kirish yo'li).
"""
import hashlib
import hmac
import secrets
from collections import defaultdict, deque
from datetime import datetime, timedelta
from time import time
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from db import get_db
from models import AuthSession, Member

SESSION_DAYS = 30
PBKDF2_ITER = 600_000          # OWASP (PBKDF2-HMAC-SHA256); eski (kamroq) hash'lar login'da yangilanadi
MIN_PASSWORD = 4


def new_token(kind: str) -> str:
    prefix = {"agent": "agt_", "human": "hum_", "session": "ses_"}[kind]
    return prefix + secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# ------------------------------------------------------------------ agent tokenini keyin ko'rsatish uchun
# Kirish hash bilan tekshiriladi; shifrlangan nusxa faqat UI'da egasi/admin qayta ko'rishi uchun.
# Kalit: AGENTHUB_SECRET (Fernet) yoki loyiha papkasidagi .agenthub-secret (avto yaratiladi, gitignore'da).
_fernet = None


def _box():
    global _fernet
    if _fernet is None:
        import os
        from cryptography.fernet import Fernet
        key = os.getenv("AGENTHUB_SECRET")
        if not key:
            path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".agenthub-secret")
            try:
                with open(path) as f:
                    key = f.read().strip()
            except FileNotFoundError:
                key = Fernet.generate_key().decode()
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w") as f:
                    f.write(key + "\n")
        _fernet = Fernet(key.encode())
    return _fernet


def seal_token(token: str) -> str:
    return _box().encrypt(token.encode()).decode()


def unseal_token(enc: Optional[str]) -> Optional[str]:
    if not enc:
        return None
    try:
        return _box().decrypt(enc.encode()).decode()
    except Exception:  # kalit almashgan yoki buzilgan
        return None


def set_agent_token(m: Member, token: str):
    """Yangi tokenni a'zoga yozadi: hash (kirish uchun) + agentlarda shifrlangan nusxa (ko'rsatish uchun)."""
    m.token_hash = hash_token(token)
    m.token_enc = seal_token(token) if m.kind == "agent" else None


# ------------------------------------------------------------------ parollar
def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ITER)
    return f"pbkdf2_sha256${PBKDF2_ITER}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: Optional[str]) -> bool:
    if not stored:
        return False
    try:
        algo, it, salt, dk = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(it))
        return hmac.compare_digest(test.hex(), dk)
    except ValueError:
        return False


def needs_rehash(stored: Optional[str]) -> bool:
    """Hash eski (kamroq iteratsiya) bo'lsa — to'g'ri paroldan keyin qayta hash qilinadi."""
    try:
        return int((stored or "").split("$")[1]) < PBKDF2_ITER
    except (IndexError, ValueError):
        return False


_dummy_hash: Optional[str] = None


def verify_dummy(password: str) -> None:
    """Login yo'q bo'lganda ham parol tekshirilgandek vaqt sarflanadi (javob vaqtidan login borligini bilib bo'lmasin)."""
    global _dummy_hash
    if _dummy_hash is None:
        _dummy_hash = hash_password(secrets.token_hex(8))
    verify_password(password, _dummy_hash)


def check_password_strength(pw: str):
    if len(pw or "") < MIN_PASSWORD:
        raise HTTPException(422, f"parol kamida {MIN_PASSWORD} belgi bo'lsin")


def generate_password() -> str:
    """Vaqtinchalik parol: o'qishga qulay, 12 belgi."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(12))
        if any(c.isdigit() for c in pw) and any(c.isalpha() for c in pw):
            return pw


# ------------------------------------------------------------------ noto'g'ri urinishlarni bloklash
class LoginThrottle:
    """10 daqiqada login bo'yicha 5 ta (IP bo'yicha 20 ta) noto'g'ri urinish → 5 daqiqa blok."""
    WINDOW, BLOCK = 600, 300

    @staticmethod
    def limit(key: str) -> int:
        return 20 if key.startswith("ip:") else 5

    def __init__(self):
        self.fails = defaultdict(deque)
        self.blocked = {}

    def check(self, *keys) -> int:
        now = time()
        for k in keys:
            until = self.blocked.get(k, 0)
            if until > now:
                return int(until - now) + 1
        return 0

    def fail(self, *keys):
        now = time()
        for k in keys:
            q = self.fails[k]
            q.append(now)
            while q and q[0] < now - self.WINDOW:
                q.popleft()
            if len(q) >= self.limit(k):
                self.blocked[k] = now + self.BLOCK
                q.clear()

    def ok(self, *keys):
        for k in keys:
            self.fails.pop(k, None)
            self.blocked.pop(k, None)


throttle = LoginThrottle()


# ------------------------------------------------------------------ sessiyalar
def create_session(db: Session, m: Member, request: Optional[Request] = None) -> str:
    token = new_token("session")
    now = datetime.utcnow()
    db.add(AuthSession(
        member_id=m.id, token_hash=hash_token(token), created_at=now, last_used_at=now,
        expires_at=now + timedelta(days=SESSION_DAYS),
        user_agent=(request.headers.get("user-agent", "")[:255] if request else None),
        ip=(request.client.host if request and request.client else None),
    ))
    return token


def member_by_token(db: Session, token: Optional[str]) -> Optional[Member]:
    if not token:
        return None
    h = hash_token(token)
    if token.startswith("ses_"):
        s = db.query(AuthSession).filter(AuthSession.token_hash == h).first()
        now = datetime.utcnow()
        if not s or s.expires_at < now:
            return None
        if (now - s.last_used_at).total_seconds() > 3600:      # soatiga bir marta yangilash
            s.last_used_at = now
            s.expires_at = now + timedelta(days=SESSION_DAYS)
            db.commit()
        m = db.get(Member, s.member_id)
        return m if m and not m.deleted_at else None
    return db.query(Member).filter(Member.token_hash == h, Member.deleted_at.is_(None)).first()


def raw_token(authorization: Optional[str], token: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return token


def current_member(
    request: Request,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> Member:
    # token faqat header'da: URL'dagi ?token= server/proxy loglariga va brauzer tarixiga tushardi (WS — o'z tekshiruvi)
    m = member_by_token(db, raw_token(authorization, None))
    if not m:
        raise HTTPException(401, "kirish talab qilinadi (token yoki sessiya noto'g'ri)")
    path = request.url.path
    note_seen(m, request.client.host if request.client else None, request.headers.get("host"),
              "web" if m.kind == "human" else "api")
    if m.kind == "agent" and path != "/api/presence" and not path.startswith("/api/activity"):   # hook hisoboti — "ishlayapti" emas
        from hub import hub  # sikl importdan qochish
        hub.touch(m, "idle" if path == "/api/wait" else "working")
    return m


# ------------------------------------------------------------------ kim qayerdan ulandi
_seen_cache: dict = {}          # member_id → (ip, host, via, vaqt) — DB'ga har so'rovda yozmaslik uchun
SEEN_EVERY_S = 300


def note_seen(m: Member, ip: Optional[str], host: Optional[str], via: str):
    """A'zoning oxirgi ulanishini eslab qoladi (o'zgarsa darhol, aks holda 5 daqiqada bir marta DB'ga)."""
    if not m or not m.id:
        return
    ip, host = (ip or "")[:64] or None, (host or "")[:255].lower() or None
    now = time()
    old = _seen_cache.get(m.id)
    if old and old[:3] == (ip, host, via) and now - old[3] < SEEN_EVERY_S:
        return
    _seen_cache[m.id] = (ip, host, via, now)
    from db import SessionLocal
    db = SessionLocal()
    try:
        db.query(Member).filter(Member.id == m.id).update(
            {"seen_ip": ip, "seen_host": host, "seen_via": via, "seen_at": datetime.utcnow()}, synchronize_session=False)
        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def require_human(me: Member = Depends(current_member)) -> Member:
    if me.kind != "human":
        raise HTTPException(403, "faqat odamlar uchun")
    return me
