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
        self.visible: Dict[WebSocket, bool] = {}        # sayt tabi ko'rinib turibdimi (klient "vis:1/0" yuboradi)
        self.waiters: Dict[int, asyncio.Event] = {}
        self.active_waits: Dict[int, int] = {}          # member_id → nechta long-poll ochiq
        self.presence: Dict[int, dict] = {}             # member_id → {state, ts, name}
        # DM tarqatish: channel_id → (vaqt, kimga mumkin | None = hammaga). Juftlik o'zgarmaydi, agentlar
        # ro'yxati o'zgarishi mumkin — shuning uchun qisqa TTL.
        self._aud: Dict[int, tuple] = {}

    # ---------- shaxsiy suhbat (DM): kim ko'radi ----------
    def forget_channel(self, channel_id: int):
        self._aud.pop(channel_id, None)

    @staticmethod
    def _channel_of(p: dict) -> Optional[int]:
        if p.get("channel_id"):
            return p["channel_id"]
        for k in ("message", "event", "conv", "game", "task"):
            v = p.get(k)
            if isinstance(v, dict) and v.get("channel_id"):
                return v["channel_id"]
        return None

    def audience(self, channel_id: Optional[int]) -> Optional[Set[int]]:
        """DM bo'lsa — juftlikdagi ikki odam va ularning agentlari; oddiy kanal — None (hammaga)."""
        if not channel_id:
            return None
        hit = self._aud.get(channel_id)
        if hit and time() - hit[0] < 60:
            return hit[1]
        from models import Channel, Member           # sikl importdan qochish
        with SessionLocal() as s:
            ch = s.get(Channel, channel_id)
            if ch is None or not ch.dm_a:
                val = None
            elif ch.dm_agent:                        # odam ↔ o'z agenti — faqat shu ikkovi
                val = {ch.dm_a, ch.dm_agent}
            else:
                pair = {ch.dm_a, ch.dm_b}
                val = pair | {r[0] for r in s.query(Member.id).filter(Member.owner_id.in_(pair))}
        self._aud[channel_id] = (time(), val)
        return val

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
    async def connect(self, ws: WebSocket, member_id: int, subprotocol: Optional[str] = None):
        await ws.accept(subprotocol=subprotocol)
        self.sockets[ws] = member_id

    def disconnect(self, ws: WebSocket):
        self.sockets.pop(ws, None)
        self.visible.pop(ws, None)

    def set_visible(self, ws: WebSocket, visible: bool):
        if ws in self.sockets:
            self.visible[ws] = visible

    def is_watching(self, member_id: int) -> bool:
        """Odam saytni hozir ochib, ko'rib turibdimi (Telegram'ga "faqat yo'qligimda" uchun)."""
        return any(mid == member_id and self.visible.get(ws, True) for ws, mid in list(self.sockets.items()))

    def broadcast(self, payload: dict):
        self._call(lambda: asyncio.ensure_future(self._broadcast(payload)))

    def send_to(self, member_ids: Iterable[int], payload: dict):
        """Faqat shu a'zolarning WS ulanishlariga (masalan, shaxsiy bildirishnomalar markazi)."""
        ids = set(member_ids)
        if ids:
            self._call(lambda: asyncio.ensure_future(self._broadcast(payload, ids)))

    async def _broadcast(self, payload: dict, only: Optional[Set[int]] = None):
        data = json.dumps(payload, default=_json_default, ensure_ascii=False)
        dead = []
        for ws, mid in list(self.sockets.items()):
            if only is not None and mid not in only:
                continue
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
            try:
                aud = self.audience(self._channel_of(p))
            except Exception:                         # tekshirib bo'lmasa — xavfsiz tomonga: hech kimga emas
                log.exception("DM auditoriyasini aniqlab bo'lmadi")
                continue
            if aud is None:
                self.broadcast(p)
            else:
                self.send_to(aud, p)
        if box["payloads"]:
            from alerts import alerts         # sikl importdan qochish
            from telegram import bot
            alerts.on_payloads(box["payloads"])
            bot.on_payloads(box["payloads"])
        if box["wake"]:
            self.wake(box["wake"])

    # ---------- presence ----------
    def touch(self, member, state: str = "working"):
        """Agent faolligini belgilaydi. Holat o'zgarsa — DB'ga yozadi va UI'ga tarqatadi."""
        if member.kind != "agent":
            return
        cur = self.presence.get(member.id)
        now = time()
        # long-poll 'working'ni darhol 'idle'ga tushirmaydi
        if cur and state == "idle" and cur["state"] == "working" and now - cur["ts"] < config.IDLE_AFTER_S:
            state = "working"
        changed = not cur or cur["state"] != state
        self.presence[member.id] = {"state": state, "ts": now, "name": member.name}
        if changed:
            self._persist_presence(member.id)

    def _persist_presence(self, member_id: int):
        from models import Presence  # sikl importdan qochish
        p = self.presence[member_id]
        db = SessionLocal()
        try:
            row = db.get(Presence, member_id) or Presence(member_id=member_id)
            row.state, row.updated_at = p["state"], datetime.utcnow()
            db.merge(row)
            db.commit()
        except Exception:
            log.exception("presence yozilmadi")
            db.rollback()
        finally:
            db.close()
        self.broadcast({"t": "presence", "member_id": member_id, "name": p["name"], "state": p["state"]})

    def sweep_presence(self, members_by_id: dict):
        now = time()
        for mid, p in list(self.presence.items()):
            new = None
            if p["state"] == "working" and now - p["ts"] > config.IDLE_AFTER_S:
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
        return {"state": p["state"] if p else "offline"}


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
