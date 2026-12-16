"""Odamlar uchun login/parol: kirish, chiqish, parolni o'zgartirish, admin tiklashi."""
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from auth import (check_password_strength, create_session, generate_password, hash_password, hash_token,
                  needs_rehash, raw_token, require_human, throttle, verify_dummy, verify_password)
from db import get_db
from models import AuthSession, Member

router = APIRouter(prefix="/api")


class LoginIn(BaseModel):
    name: str
    password: str


class PasswordIn(BaseModel):
    old: str
    new: str


class ResetIn(BaseModel):
    password: Optional[str] = None     # bo'lmasa — vaqtinchalik parol yaratiladi


@router.post("/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    name = body.name.strip().lower()
    ip = request.client.host if request.client else "?"
    wait = throttle.check(f"u:{name}", f"ip:{ip}")
    if wait:
        raise HTTPException(429, f"Juda ko'p noto'g'ri urinish. {wait // 60 + 1} daqiqadan keyin qayta urinib ko'ring.")
    m = db.query(Member).filter(Member.name == name, Member.kind == "human", Member.deleted_at.is_(None)).first()
    if not m or not m.password_hash:
        verify_dummy(body.password)               # javob vaqti login borligini oshkor qilmasin
    if not m or not verify_password(body.password, m.password_hash):
        throttle.fail(f"u:{name}", f"ip:{ip}")
        raise HTTPException(401, "Login yoki parol noto'g'ri")
    throttle.ok(f"u:{name}")
    if needs_rehash(m.password_hash):             # eski (240k) hash → joriy iteratsiya bilan
        m.password_hash = hash_password(body.password)
    token = create_session(db, m, request)
    db.commit()
    from routers.events import member_json
    return {"token": token, "member": member_json(m)}


@router.post("/logout")
def logout(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    tok = raw_token(authorization, None)
    if tok and tok.startswith("ses_"):
        db.query(AuthSession).filter(AuthSession.token_hash == hash_token(tok)).delete()
        db.commit()
    return {"ok": True}


@router.post("/me/password")
def change_password(body: PasswordIn, authorization: Optional[str] = Header(None),
                    me: Member = Depends(require_human), db: Session = Depends(get_db)):
    if me.password_hash and not verify_password(body.old, me.password_hash):
        raise HTTPException(403, "Joriy parol noto'g'ri")
    check_password_strength(body.new)
    me = db.get(Member, me.id)
    me.password_hash = hash_password(body.new)
    # boshqa qurilmalardagi sessiyalar bekor qilinadi, joriysi qoladi
    cur = raw_token(authorization, None)
    q = db.query(AuthSession).filter(AuthSession.member_id == me.id)
    if cur and cur.startswith("ses_"):
        q = q.filter(AuthSession.token_hash != hash_token(cur))
    q.delete(synchronize_session=False)
    db.commit()
    return {"ok": True}


@router.post("/members/{name}/password")
def reset_password(name: str, body: ResetIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """Admin odamga yangi (vaqtinchalik) parol beradi. Uning barcha sessiyalari bekor bo'ladi."""
    if not me.is_admin:
        raise HTTPException(403, "faqat admin")
    m = db.query(Member).filter(Member.name == name.lower(), Member.deleted_at.is_(None)).first()
    if not m or m.kind != "human":
        raise HTTPException(404, "bunday odam yo'q")
    pw = body.password or generate_password()
    check_password_strength(pw)
    m.password_hash = hash_password(pw)
    db.query(AuthSession).filter(AuthSession.member_id == m.id).delete(synchronize_session=False)
    db.commit()
    throttle.ok(f"u:{m.name}")
    return {"name": m.name, "password": pw}
