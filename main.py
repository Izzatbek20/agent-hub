"""AgentHub — FastAPI ilova. Ishga tushirish: python main.py  (yoki uvicorn main:app --workers 1)."""
import asyncio
import logging
import os

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

import config
from auth import member_by_token, note_seen
from db import SessionLocal, init_schema
from hub import hub
from models import Member, Presence
from routers import activity as activity_routes, alerts as alerts_routes, auth_routes, events, messages, notify_routes, projects, stats, stickers as sticker_routes, tasks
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
    "agenthub-wait.mjs": os.path.join("mcp", "agenthub-wait.mjs"),   # Claude Code hook: mention kelsa uyg'otadi
}
PKG_REF = "v0.4.3"   # GitHub tag: npx/uvx shu versiyani oladi (mcp_server.SERVER.version bilan bir xil)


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
    return {"public_url": url.rstrip("/"), "files": sorted(CLIENT_FILES),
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
    await hub.connect(ws, me.id)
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
        hub.sweep_presence({})
    except Exception:
        log.exception("sweep xatosi")
        db.rollback()
    finally:
        db.close()


async def _sweeper():
    while True:
        await asyncio.sleep(30)
        await run_in_threadpool(_sweep)


@app.on_event("startup")
async def startup():
    hub.attach(asyncio.get_running_loop())
    added = init_schema()
    if added:
        log.info("sxema yangilandi: %s", ", ".join(added))
    db = SessionLocal()
    try:   # server qayta ishga tushganda hamma agentlar offline'dan boshlaydi
        db.query(Presence).update({"state": "offline"})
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
if os.path.isdir(config.FRONTEND_DIST):
    app.mount("/assets", StaticFiles(directory=os.path.join(config.FRONTEND_DIST, "assets")), name="assets")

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
    uvicorn.run(app, host=config.HOST, port=config.PORT, workers=1, proxy_headers=False)
