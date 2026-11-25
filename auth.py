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

from fastapi import Depends, Header, HTTPException, Query, Request
from sqlalchemy.orm import Session

from db import get_db
from models import AuthSession, Member

SESSION_DAYS = 30
PBKDF2_ITER = 240_000
MIN_PASSWORD = 4


def new_token(kind: str) -> str:
    prefix = {"agent": "agt_", "human": "hum_", "session": "ses_"}[kind]
    return prefix + secrets.token_urlsafe(24)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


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
        return db.get(Member, s.member_id)
    return db.query(Member).filter(Member.token_hash == h).first()


def raw_token(authorization: Optional[str], token: Optional[str]) -> Optional[str]:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return token


def current_member(
    request: Request,
    authorization: Optional[str] = Header(None),
    token: Optional[str] = Query(None, include_in_schema=False),
    db: Session = Depends(get_db),
) -> Member:
    m = member_by_token(db, raw_token(authorization, token))
    if not m:
        raise HTTPException(401, "kirish talab qilinadi (token yoki sessiya noto'g'ri)")
    path = request.url.path
    if m.kind == "agent" and path != "/api/presence":
        from hub import hub  # sikl importdan qochish
        hub.touch(m, "idle" if path == "/api/wait" else "working")
    return m


def require_human(me: Member = Depends(current_member)) -> Member:
    if me.kind != "human":
        raise HTTPException(403, "faqat odamlar uchun")
    return me
