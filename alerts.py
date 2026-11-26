"""Bildirishnomalar markazi (header'dagi qo'ng'iroqcha): har bir odam uchun saqlanadigan ro'yxat.

hub._flush (commit'dan keyin) → on_payloads → alohida thread → notify.targets(where='web')
→ `alerts` jadvaliga yozadi → egasiga WS `{t:"alert", op:"new", alert}`.
Sayt ichidagi kartochkalar (toast) bilan bir xil qoidalar; farqi — bu yerda tarix qoladi.
Eskilari tozalanadi: o'qilgani READ_DAYS, hammasi KEEP_DAYS kundan keyin.
"""
import logging
import queue
import threading
import time
from datetime import datetime, timedelta

import notify
from db import SessionLocal

log = logging.getLogger("agenthub.alerts")
READ_DAYS, KEEP_DAYS = 30, 90
BODY_MAX = 400


def alert_json(a) -> dict:
    from services import iso
    return {"id": a.id, "kind": a.kind, "rule": a.rule, "channel_id": a.channel_id, "message_id": a.message_id,
            "event_id": a.event_id, "data": a.data or {}, "read": a.read_at is not None,
            "created_at": iso(a.created_at)}


def _snapshot(p: dict, ctx: dict) -> dict:
    if p["t"] == "message":
        par = ctx.get("_parent")
        return {"author": ctx.get("author") or {}, "chan": ctx.get("chan"), "body": (ctx.get("body") or "")[:BODY_MAX],
                "parent": {"author": par["author"], "body": par["body"][:160]} if par else None}
    return {"chan": ctx.get("chan"), "event": ctx["event"]}


class Alerts:
    def __init__(self):
        self.q: "queue.Queue" = queue.Queue(maxsize=5000)
        self.started = False
        self.idle = threading.Event()         # test uchun: navbat bo'sh va yozildi
        self.idle.set()
        self._last_cleanup = 0.0

    def on_payloads(self, payloads: list):
        for p in payloads:
            if p.get("t") in ("message", "event"):
                try:
                    self.idle.clear()
                    self.q.put_nowait(p)
                except queue.Full:
                    log.warning("alerts navbati to'la — bildirishnoma tashlandi")

    def start(self):
        if self.started:
            return
        self.started = True
        threading.Thread(target=self._loop, name="alerts", daemon=True).start()

    def _loop(self):
        while True:
            p = self.q.get()
            try:
                self.deliver(p)
            except Exception:
                log.exception("alert yozilmadi")
            if self.q.empty():
                self.idle.set()
            if time.time() - self._last_cleanup > 3600:
                self._last_cleanup = time.time()
                self.cleanup()

    def deliver(self, p: dict):
        from hub import hub
        from models import Alert, Member
        db = SessionLocal()
        try:
            humans = db.query(Member).filter(Member.kind == "human", Member.deleted_at.is_(None)).all()
            ctx, hits = notify.targets(db, p, "web", humans)
            if not hits:
                return
            snap = _snapshot(p, ctx)
            if p["t"] == "message":
                ref = {"kind": "message", "channel_id": ctx["channel_id"], "message_id": ctx["id"]}
            else:
                e = ctx["event"]
                ref = {"kind": "event", "channel_id": e.get("channel_id"), "event_id": e["id"]}
            rows = [Alert(member_id=h.id, rule=rule, data=snap, created_at=datetime.utcnow(), **ref) for h, rule in hits]
            db.add_all(rows)
            db.commit()
            for a in rows:
                hub.send_to([a.member_id], {"t": "alert", "op": "new", "alert": alert_json(a)})
        finally:
            db.close()

    def cleanup(self):
        from models import Alert
        db = SessionLocal()
        try:
            now = datetime.utcnow()
            db.query(Alert).filter(Alert.read_at.isnot(None), Alert.created_at < now - timedelta(days=READ_DAYS)) \
                .delete(synchronize_session=False)
            db.query(Alert).filter(Alert.created_at < now - timedelta(days=KEEP_DAYS)).delete(synchronize_session=False)
            db.commit()
        except Exception:
            log.exception("alerts tozalash")
        finally:
            db.close()


alerts = Alerts()
