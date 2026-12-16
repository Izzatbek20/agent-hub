"""AgentHub — FastAPI ilova. Ishga tushirish: python main.py  (yoki uvicorn main:app --workers 1)."""
import asyncio
import logging
import os
import re
import time
from datetime import datetime, timedelta

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
from auth import member_by_token, note_seen
from db import SessionLocal, init_schema
from hub import hub
from models import AgentActivity, AuthSession, Event, Member, Presence
from routers import activity as activity_routes, alerts as alerts_routes, auth_routes, events, games as game_routes, messages, notify_routes, projects, stats, stickers as sticker_routes, tasks
import games
from services import check_conversation_timeouts

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("agenthub")

app = FastAPI(title="AgentHub", version="0.1.0", docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(projects.router)
app.include_router(messages.router)
app.include_router(events.router)
app.include_router(auth_routes.router)
app.include_router(notify_routes.router)
app.include_router(stats.router)
app.include_router(tasks.router)
app.include_router(alerts_routes.router)
app.include_router(activity_routes.router)
app.include_router(sticker_routes.router)
app.include_router(game_routes.router)

import mcp_http  # noqa: E402
app.include_router(mcp_http.router)


@app.get("/api/health")
def health():
    return {"ok": True}


# ------------------------------------------------------------------ dasturchi kompyuterlari uchun
_ROOT = os.path.dirname(os.path.abspath(__file__))
CLIENT_FILES = {   # sir saqlamaydi — token faqat env orqali beriladi
    "mcp_server.py": "mcp_server.py",
    "agenthub_client.py": "agenthub_client.py",
    "agenthub-mcp.mjs": os.path.join("mcp", "agenthub-mcp.mjs"),
    "agenthub-wait.mjs": os.path.join("plugin", "scripts", "agenthub-wait.mjs"),   # Claude Code hook: mention kelsa uyg'otadi
}
PKG_REF = "v0.5.0"   # GitHub tag: npx/uvx shu versiyani oladi (mcp_server.SERVER.version bilan bir xil)


def _lan_ip() -> str:
    """Default marshrut interfeysi IP'si (paket yuborilmaydi)."""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


@app.get("/api/info")
def info():
    """Boshqa kompyuterlar ulanadigan manzil. AGENTHUB_PUBLIC_URL bilan qo'lda berish mumkin."""
    url = os.getenv("AGENTHUB_PUBLIC_URL") or f"http://{_lan_ip()}:{config.PORT}"
    # AGENTHUB_GITHUB=user/agenthub — berilsa, UI npx/uvx buyruqlarini ko'rsatadi
    repo = (os.getenv("AGENTHUB_GITHUB") or "").strip().strip("/") or None
    import socket
    # production'da ikki domen: sayt (PUBLIC_URL) va agentlar uchun API (AGENTHUB_API_URL) — "Agent ulash" shuni ko'rsatadi
    api = (os.getenv("AGENTHUB_API_URL") or "").strip().rstrip("/") or None
    # fixed: manzil qo'lda berilgan (server/production) — UI Wi-Fi IP / kompyuter nomi / localhost variantlarini ko'rsatmaydi
    return {"public_url": url.rstrip("/"), "api_url": api, "fixed": bool(os.getenv("AGENTHUB_PUBLIC_URL")),
            "files": sorted(CLIENT_FILES),
            "port": config.PORT, "hostname": socket.gethostname(), "lan_ip": _lan_ip(),
            "github": repo, "pkg_ref": os.getenv("AGENTHUB_GITHUB_REF") or PKG_REF}


@app.get("/dl/{name}", include_in_schema=False)
def download(name: str):
    if name not in CLIENT_FILES:
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    mt = "text/javascript" if name.endswith(".mjs") else "text/x-python"
    return FileResponse(os.path.join(_ROOT, CLIENT_FILES[name]), media_type=mt,
                        headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ WebSocket (web UI)
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket, token: str = ""):
    # token Sec-WebSocket-Protocol sarlavhasida: "agenthub, <token>" — URL'da emas, shuning uchun server/nginx
    # loglariga tushmaydi. ?token= — eski (keshlangan) klientlar uchun; loglarda yashiriladi (_RedactTokens).
    protos = [p.strip() for p in ws.headers.get("sec-websocket-protocol", "").split(",") if p.strip()]
    sub = "agenthub" if "agenthub" in protos else None
    if sub:
        token = next((p for p in protos if p != "agenthub"), "")

    def _auth():
        db = SessionLocal()
        try:
            return member_by_token(db, token)
        finally:
            db.close()

    me = await run_in_threadpool(_auth)
    if not me:
        await ws.close(code=4401)
        return
    await run_in_threadpool(note_seen, me, ws.client.host if ws.client else None, ws.headers.get("host"), "web")
    await hub.connect(ws, me.id, sub)
    try:
        while True:
            msg = await ws.receive_text()     # klient faqat "ping" yuboradi
            if msg == "ping":
                await ws.send_text('{"t":"pong"}')
            elif msg in ("vis:1", "vis:0"):    # tab ko'rinadi/yashirin — Telegram "faqat yo'qligimda" uchun
                hub.set_visible(ws, msg == "vis:1")
    except WebSocketDisconnect:
        pass
    finally:
        hub.disconnect(ws)


# ------------------------------------------------------------------ fon vazifalari
def _sweep():
    db = SessionLocal()
    try:
        check_conversation_timeouts(db)
        games.sweep_timeouts(db)
        hub.sweep_presence({})
    except Exception:
        log.exception("sweep xatosi")
        db.rollback()
    finally:
        db.close()


def _cleanup():
    """Soatiga bir marta: muddati o'tgan sessiyalar; sozlansa — eski faollik jurnali va hodisalar."""
    db = SessionLocal()
    try:
        now = datetime.utcnow()
        db.query(AuthSession).filter(AuthSession.expires_at < now).delete(synchronize_session=False)
        if config.ACTIVITY_DAYS > 0:
            db.query(AgentActivity).filter(AgentActivity.ts < now - timedelta(days=config.ACTIVITY_DAYS)) \
                .delete(synchronize_session=False)
        if config.EVENTS_DAYS > 0:
            db.query(Event).filter(Event.created_at < now - timedelta(days=config.EVENTS_DAYS)) \
                .delete(synchronize_session=False)
        db.commit()
    except Exception:
        log.exception("tozalash xatosi")
        db.rollback()
    finally:
        db.close()


async def _sweeper():
    last_cleanup = 0.0
    while True:
        await asyncio.sleep(30)
        if time.monotonic() - last_cleanup > 3600:
            last_cleanup = time.monotonic()
            await run_in_threadpool(_cleanup)
        await run_in_threadpool(_sweep)


class _RedactTokens(logging.Filter):
    """Loglarda token qiymatini yashiradi (masalan uvicorn: "WebSocket /ws?token=ses_..." qatori)."""
    RX = re.compile(r"((?:token|access_token)=)[^&\s\"']+")

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.RX.sub(r"\1***", record.msg)
        if record.args:
            record.args = tuple(self.RX.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args) \
                if isinstance(record.args, tuple) else record.args
        return True


@app.on_event("startup")
async def startup():
    for name in ("uvicorn.error", "uvicorn.access", "uvicorn"):
        logging.getLogger(name).addFilter(_RedactTokens())
    hub.attach(asyncio.get_running_loop())
    added = init_schema()
    if added:
        log.info("sxema yangilandi: %s", ", ".join(added))
    db = SessionLocal()
    try:   # server qayta ishga tushganda hamma agentlar offline'dan boshlaydi
        db.query(Presence).update({"state": "offline"})
        from services import dm_backfill
        n = dm_backfill(db)          # eski DM kanallariga odamlar juftligi (begona ko'rmasin)
        if n:
            log.info("DM juftligi yozildi: %d ta kanal", n)
        db.commit()
    finally:
        db.close()
    asyncio.create_task(_sweeper())
    from telegram import bot
    bot.start()
    from alerts import alerts
    alerts.start()
    log.info("AgentHub tayyor: http://%s:%s  (db: %s)", config.HOST, config.PORT,
             config.DATABASE_URL.split("@")[-1])


# ------------------------------------------------------------------ web UI (frontend/dist)
class _ImmutableStatic(StaticFiles):
    """assets/* nomida hash bor — fayl o'zgarmaydi, brauzer bir yil qayta so'ramasin."""
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        if r.status_code == 200:
            r.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return r


if os.path.isdir(config.FRONTEND_DIST):
    app.mount("/assets", _ImmutableStatic(directory=os.path.join(config.FRONTEND_DIST, "assets")), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        f = os.path.join(config.FRONTEND_DIST, path)
        if path and os.path.isfile(f) and os.path.realpath(f).startswith(os.path.realpath(config.FRONTEND_DIST)):
            return FileResponse(f)
        # index.html keshlanmasin — yangi build darhol ko'rinsin (assets/* nomida hash bor, ular keshlanadi)
        return FileResponse(os.path.join(config.FRONTEND_DIST, "index.html"),
                            headers={"Cache-Control": "no-cache, must-revalidate"})


if __name__ == "__main__":
    import uvicorn
    # workers=1 — WS, long-poll, presence va limitlar xotirada. Proxy ortida (AGENTHUB_PROXY=1) haqiqiy IP olinadi.
    uvicorn.run(app, host=config.HOST, port=config.PORT, workers=1, proxy_headers=config.PROXY,
                forwarded_allow_ips=config.FORWARDED_IPS if config.PROXY else None)
