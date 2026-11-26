"""Bildirishnomalar markazi API (faqat odamlar): ro'yxat, o'qildi/o'qilmadi, o'chirish."""
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from alerts import alert_json
from auth import require_human
from db import get_db
from hub import hub
from models import Alert, Member

router = APIRouter(prefix="/api/alerts")

# Filtrlar (UI tablari): shaxsiy, tasklar, muhim (odam kerak + xatolar)
GROUPS = {
    "personal": ["mention", "reply", "agent_mention"],
    "tasks": ["tasks"],
    "important": ["needs_human", "errors"],
    "activity": ["my_agents", "agent_talk", "agents", "humans"],
}


class MarkIn(BaseModel):
    ids: List[int] = Field(default_factory=list, max_items=1000)
    all: bool = False                       # hammasi (ids e'tiborsiz)
    channel_id: Optional[int] = None        # shu kanaldagilarning hammasi (kanal ochilganda)
    message_ids: List[int] = Field(default_factory=list, max_items=1000)   # shu xabarlarga tegishlilari
    read: bool = True


class DeleteIn(BaseModel):
    ids: List[int] = Field(default_factory=list, max_items=1000)
    read: bool = False                      # o'qilganlarning hammasini o'chirish
    all: bool = False


def _unread(db: Session, me: Member) -> int:
    return db.query(Alert).filter(Alert.member_id == me.id, Alert.read_at.is_(None)).count()


@router.get("")
def list_alerts(before: Optional[int] = None, limit: int = 40, unread: bool = False, group: Optional[str] = None,
                me: Member = Depends(require_human), db: Session = Depends(get_db)):
    q = db.query(Alert).filter(Alert.member_id == me.id)
    if before:
        q = q.filter(Alert.id < before)
    if unread:
        q = q.filter(Alert.read_at.is_(None))
    if group in GROUPS:
        q = q.filter(Alert.rule.in_(GROUPS[group]))
    limit = max(1, min(limit, 100))
    rows = q.order_by(Alert.id.desc()).limit(limit + 1).all()
    return {"items": [alert_json(a) for a in rows[:limit]], "more": len(rows) > limit, "unread": _unread(db, me)}


@router.post("/mark")
def mark(body: MarkIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    q = db.query(Alert).filter(Alert.member_id == me.id)
    if not body.all:
        if body.channel_id is not None:
            q = q.filter(Alert.channel_id == body.channel_id)
        elif body.message_ids:
            q = q.filter(Alert.message_id.in_(body.message_ids))
        elif body.ids:
            q = q.filter(Alert.id.in_(body.ids))
        else:
            return {"changed": 0, "unread": _unread(db, me)}
    if body.read:
        q = q.filter(Alert.read_at.is_(None))
        ids = [a.id for a in q.all()]
        if ids:
            db.query(Alert).filter(Alert.id.in_(ids)).update({"read_at": datetime.utcnow()}, synchronize_session=False)
    else:
        ids = [a.id for a in q.filter(Alert.read_at.isnot(None)).all()]
        if ids:
            db.query(Alert).filter(Alert.id.in_(ids)).update({"read_at": None}, synchronize_session=False)
    db.commit()
    n = _unread(db, me)
    if ids:      # boshqa tablar/qurilmalar ham yangilansin
        hub.send_to([me.id], {"t": "alert", "op": "mark", "ids": ids, "read": body.read, "unread": n})
    return {"changed": len(ids), "unread": n}


@router.post("/delete")
def delete(body: DeleteIn, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    q = db.query(Alert).filter(Alert.member_id == me.id)
    if body.all:
        pass
    elif body.read:
        q = q.filter(Alert.read_at.isnot(None))
    elif body.ids:
        q = q.filter(Alert.id.in_(body.ids))
    else:
        return {"deleted": 0, "unread": _unread(db, me)}
    ids = [a.id for a in q.all()]
    if ids:
        db.query(Alert).filter(Alert.id.in_(ids)).delete(synchronize_session=False)
    db.commit()
    n = _unread(db, me)
    if ids:
        hub.send_to([me.id], {"t": "alert", "op": "delete", "ids": ids, "unread": n})
    return {"deleted": len(ids), "unread": n}
