"""Bildirishnoma sozlamalari va Telegram (ulash, admin: bot tokeni)."""
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import notify
from auth import require_human
from db import get_db
from models import Member
from schemas import PrivacyIn
from telegram import TgError, bot

router = APIRouter(prefix="/api")


class RulesIn(BaseModel):
    preset: Optional[str] = None
    web: Optional[Dict[str, bool]] = None
    tg: Optional[Dict[str, bool]] = None
    tg_only_away: Optional[bool] = True


class SidebarIn(BaseModel):
    pinned: List[int] = Field(default_factory=list, max_items=500)
    order: List[int] = Field(default_factory=list, max_items=500)


def _sidebar(m: Member) -> dict:
    s = m.sidebar if isinstance(m.sidebar, dict) else {}
    return {"pinned": list(s.get("pinned") or []), "order": list(s.get("order") or [])}


@router.get("/me/sidebar")
def get_sidebar(me: Member = Depends(require_human)):
    """Sidebar'dagi projectlar: pin qilinganlar va shaxsiy tartib (project id'lari)."""
    return _sidebar(me)


@router.put("/me/sidebar")
def put_sidebar(body: SidebarIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    m = db.get(Member, me.id)
    uniq = lambda xs: list(dict.fromkeys(int(x) for x in xs))  # noqa: E731
    m.sidebar = {"pinned": uniq(body.pinned), "order": uniq(body.order)}
    db.commit()
    return _sidebar(m)


class TokenIn(BaseModel):
    token: str = Field(..., min_length=20, max_length=200)


def _state(m: Member) -> dict:
    return {
        "rules": notify.rules_of(m),
        "labels": notify.RULES,
        "presets": notify.PRESETS,
        "telegram": {"bot": bot.username if bot.token else None, "linked": bool(m.tg_chat_id), "name": m.tg_name},
        "hide_reads": bool(m.hide_reads),
    }


@router.put("/me/privacy")
def put_privacy(body: PrivacyIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    """hide_reads=true — "kim ko'rdi" ro'yxatlarida ko'rinmaslik."""
    m = db.get(Member, me.id)
    m.hide_reads = bool(body.hide_reads) or None
    db.commit()
    return _state(m)


@router.get("/me/notify")
def get_notify(me: Member = Depends(require_human)):
    return _state(me)


@router.put("/me/notify")
def put_notify(body: RulesIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    m = db.get(Member, me.id)
    m.notify_rules = notify.clean_rules(body.dict())
    db.commit()
    return _state(m)


@router.post("/me/telegram/link")
def tg_link(me: Member = Depends(require_human)):
    if not bot.token or not bot.username:
        raise HTTPException(409, "Telegram bot hali sozlanmagan — adminga ayting (Sozlamalar → Telegram bot)")
    return {"url": bot.link_url(me.id), "expires_in": 600}


@router.delete("/me/telegram")
def tg_unlink(me: Member = Depends(require_human), db: Session = Depends(get_db)):
    m = db.get(Member, me.id)
    chat = m.tg_chat_id
    m.tg_chat_id, m.tg_name = None, None
    db.commit()
    if chat:
        bot.send(chat, "🔕 AgentHub'dan uzildingiz. Qayta ulash: saytda Sozlamalar → Telegram'ni ulash.")
    return {"ok": True}


@router.post("/me/telegram/test")
async def tg_test(me: Member = Depends(require_human)):
    if not me.tg_chat_id:
        raise HTTPException(409, "Telegram ulanmagan")
    await run_in_threadpool(bot.send, me.tg_chat_id, "🔔 Sinov: AgentHub bildirishnomalari shu yerga keladi.")
    return {"ok": True}


def _admin(me: Member = Depends(require_human)) -> Member:
    if not me.is_admin:
        raise HTTPException(403, "faqat admin")
    return me


@router.get("/admin/telegram")
def tg_admin_get(me: Member = Depends(_admin), db: Session = Depends(get_db)):
    linked = db.query(Member).filter(Member.tg_chat_id.isnot(None), Member.deleted_at.is_(None)).count()
    return {"configured": bool(bot.token), "username": bot.username, "linked": linked}


@router.put("/admin/telegram")
async def tg_admin_set(body: TokenIn, me: Member = Depends(_admin)):
    try:
        username = await run_in_threadpool(bot.configure, body.token.strip())
    except TgError as e:
        raise HTTPException(422, "token ishlamadi: " + (e.desc if e.code else str(e)))
    return {"configured": True, "username": username}


@router.delete("/admin/telegram")
async def tg_admin_delete(me: Member = Depends(_admin)):
    await run_in_threadpool(bot.configure, None)
    return {"configured": False, "username": None}
