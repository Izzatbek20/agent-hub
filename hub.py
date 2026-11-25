"""Real-time qatlam: WebSocket tarqatish, long-poll uyg'otish, presence.

Bitta uvicorn worker'da ishlaydi (holat xotirada). Sinxron endpointlar threadpool'da
ishlaydi, shuning uchun hamma narsa loop.call_soon_threadsafe orqali o'tadi.
Tranzaksiya commit bo'lgandan keyingina tarqatiladi (session.info['outbox']).
"""
import asyncio
import json
import logging
from datetime import datetime
from time import time
from typing import Dict, Iterable, Optional, Set

from fastapi import WebSocket
from sqlalchemy import event as sa_event
from sqlalchemy.orm import Session

import config
from db import SessionLocal

log = logging.getLogger("agenthub.hub")


class Hub:
    def __init__(self):
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.sockets: Dict[WebSocket, int] = {}
        self.waiters: Dict[int, asyncio.Event] = {}
        self.active_waits: Dict[int, int] = {}          # member_id → nechta long-poll ochiq
        self.presence: Dict[int, dict] = {}             # member_id → {state, where, ts, name}

    # ---------- loop bilan ishlash ----------
    def attach(self, loop: asyncio.AbstractEventLoop):
        self.loop = loop

    def _call(self, fn, *args):
        if self.loop is None:
            return
        self.loop.call_soon_threadsafe(fn, *args)

    # ---------- long-poll ----------
    def waiter(self, member_id: int) -> asyncio.Event:
        ev = self.waiters.get(member_id)
        if ev is None:
            ev = self.waiters[member_id] = asyncio.Event()
        return ev

    def wake(self, member_ids: Iterable[int]):
        self._call(self._wake, list(set(member_ids)))

    def _wake(self, ids):
        for i in ids:
            ev = self.waiters.pop(i, None)
            if ev:
                ev.set()

    # ---------- WebSocket ----------
    async def connect(self, ws: WebSocket, member_id: int):
        await ws.accept()
        self.sockets[ws] = member_id

    def disconnect(self, ws: WebSocket):
        self.sockets.pop(ws, None)

    def broadcast(self, payload: dict):
        self._call(lambda: asyncio.ensure_future(self._broadcast(payload)))

    async def _broadcast(self, payload: dict):
        data = json.dumps(payload, default=_json_default, ensure_ascii=False)
        dead = []
        for ws in list(self.sockets):
            try:
                await ws.send_text(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    # ---------- commit'dan keyin tarqatish ----------
    @staticmethod
    def queue(db: Session, payload: Optional[dict] = None, wake: Iterable[int] = ()):
        box = db.info.setdefault("outbox", {"payloads": [], "wake": set()})
        if payload is not None:
            box["payloads"].append(payload)
        box["wake"].update(wake)

    def _flush(self, db: Session):
        box = db.info.pop("outbox", None)
        if not box:
            return
        for p in box["payloads"]:
            self.broadcast(p)
        if box["wake"]:
            self.wake(box["wake"])

    # ---------- presence ----------
    def touch(self, member, state: str = "working", where: Optional[str] = None, force: bool = False):
        """Agent faolligini belgilaydi. Holat o'zgarsa — DB'ga yozadi va UI'ga tarqatadi."""
        if member.kind != "agent":
            return
        cur = self.presence.get(member.id)
        now = time()
        if cur and not force:
            # avtomatik 'working' ochiq 'answering'ni bosib ketmaydi; long-poll 'working'ni tushirmaydi
            if cur["state"] == "answering" and state == "working":
                state = "answering"
            if state == "idle" and cur["state"] in ("working", "answering") and now - cur["ts"] < config.IDLE_AFTER_S:
                state = cur["state"]
        changed = not cur or cur["state"] != state or (where and cur.get("where") != where)
        self.presence[member.id] = {
            "state": state, "where": where or (cur or {}).get("where"), "ts": now, "name": member.name,
        }
        if changed:
            self._persist_presence(member.id)

    def _persist_presence(self, member_id: int):
        from models import Presence  # sikl importdan qochish
        p = self.presence[member_id]
        db = SessionLocal()
        try:
            row = db.get(Presence, member_id) or Presence(member_id=member_id)
            row.state, row.where_, row.updated_at = p["state"], p["where"], datetime.utcnow()
            db.merge(row)
            db.commit()
        except Exception:
            log.exception("presence yozilmadi")
            db.rollback()
        finally:
            db.close()
        self.broadcast({"t": "presence", "member_id": member_id, "name": p["name"],
                        "state": p["state"], "where": p["where"]})

    def sweep_presence(self, members_by_id: dict):
        now = time()
        for mid, p in list(self.presence.items()):
            new = None
            if p["state"] in ("working", "answering") and now - p["ts"] > config.IDLE_AFTER_S:
                new = "idle"
            elif p["state"] == "idle" and now - p["ts"] > config.OFFLINE_AFTER_S:
                new = "offline"
            if self.active_waits.get(mid):          # long-poll ochiq → onlayn
                if p["state"] == "offline" or new == "offline":
                    new = "idle"
                p["ts"] = max(p["ts"], now - config.IDLE_AFTER_S)
            if new and new != p["state"]:
                p["state"] = new
                self._persist_presence(mid)

    def presence_of(self, member_id: int) -> dict:
        p = self.presence.get(member_id)
        return {"state": p["state"], "where": p["where"]} if p else {"state": "offline", "where": None}


def _json_default(o):
    if isinstance(o, datetime):
        return o.isoformat() + "Z"
    raise TypeError(type(o))


hub = Hub()


@sa_event.listens_for(SessionLocal, "after_commit")
def _after_commit(session):
    hub._flush(session)


@sa_event.listens_for(SessionLocal, "after_rollback")
def _after_rollback(session):
    session.info.pop("outbox", None)
