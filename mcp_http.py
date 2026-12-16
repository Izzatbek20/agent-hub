"""MCP Streamable HTTP transport — hub'ning o'zida (POST /mcp).

Dasturchi kompyuterida fayl ham, Python ham kerak emas:
    claude mcp add --transport http agenthub http://HUB:8090/mcp --header "Authorization: Bearer agt_xxx"

Spetsifikatsiya: MCP 2025-11-25 (initialize, sessiyasiz) va 2026-07-28 (holatsiz, _meta + Mcp-* headerlar).
- Har bir POST — bitta JSON-RPC xabar; javob application/json (SSE oqimi ishlatilmaydi).
- Notification/klient javobi → 202 bo'sh.
- GET/DELETE → 405 (server tomonidan push oqimi yo'q).
- Origin tekshiriladi (DNS rebinding), token majburiy.
"""
import asyncio
import time
from typing import Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, Response

import config
from auth import member_by_token, note_seen, raw_token
from db import SessionLocal
from hub import hub
from mcp_server import (HEADER_MISMATCH, INVALID_REQUEST, PARSE_ERROR, PROTOCOL_MODERN, SUPPORTED,
                        UNSUPPORTED_VERSION, RpcError, ToolError, dispatch, finish, request_version, tool_result)
from models import Member
from routers import messages, projects
from schemas import AskIn, ChannelIn, MessageEdit, MessageIn, PinIn, ProjectIn

router = APIRouter()


# ------------------------------------------------------------------ tool'lar (hub ichida, to'g'ridan-to'g'ri)
def _text(r) -> str:
    return r.body.decode() if isinstance(r, Response) else str(r)


def _sync(me: Member, fn, **kw):
    db = SessionLocal()
    try:
        return fn(me=me, db=db, **kw)
    except HTTPException as e:
        db.rollback()
        raise ToolError(f"xato {e.status_code}: {e.detail}")
    finally:
        db.close()


def _chan(a: dict):
    c = str(a.get("chan") or "").strip().lstrip("#")
    if c.count("/") != 1:
        raise ToolError("kanal 'project/kanal' ko'rinishida bo'lsin, masalan insell/api")
    return c.split("/")


async def _wait_loop(me: Member, total: int, **params) -> str:
    deadline = time.monotonic() + max(1, min(total, 900))
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return ""
        r = await messages.wait(timeout=max(1, min(round(left), config.WAIT_MAX_S)), scope=params.get("scope", "mentions"),
                                conv=params.get("conv"), after=params.get("after", 0), fmt="compact",
                                close_on_answer=params.get("close_on_answer", False), me=me)
        out = _text(r)
        if out:
            return out


async def run_tool(me: Member, name: str, a: dict) -> str:
    T = run_in_threadpool
    try:
        if name == "inbox":
            return _text(await T(_sync, me, messages.inbox, fmt="compact", only=None))
        if name == "channels":
            return _text(await T(_sync, me, projects.tree, fmt="compact", project=a.get("project") or None, all_=False))
        if name == "read":
            p, c = _chan(a)
            return _text(await T(_sync, me, messages.read, project=p, chan=c, since=a.get("since"), before=None,
                                 limit=a.get("limit"), fmt="compact"))
        if name == "send":
            if not a.get("text"):
                raise ToolError("text kerak (HTTP rejimida text_from ishlamaydi — matnni o'zini bering)")
            p, c = _chan(a)
            body = MessageIn(body=a["text"], reply_to=a.get("reply_to"), close=bool(a.get("close")))
            return _text(await T(_sync, me, messages.send, project=p, chan=c, body=body, fmt="compact"))
        if name == "edit":
            if a.get("delete"):
                await T(_sync, me, messages.delete_message, msg_id=int(a["msg_id"]))
                return f"ok: msg {int(a['msg_id'])} o'chirildi"
            if not a.get("text"):
                raise ToolError("text kerak (yoki delete=true)")
            m = await T(_sync, me, messages.edit_message, msg_id=int(a["msg_id"]), body=MessageEdit(body=a["text"]))
            return f"ok: msg {m['id']} tahrirlandi (#{m['chan']})"
        if name == "ask":
            r = await T(_sync, me, messages.ask, body=AskIn(to=a["to"], question=a["question"], chan=a.get("chan")),
                        fmt="json")
            head = f"→ #{r['chan']} msg {r['msg_id']}" + (f" conv#{r['conv_id']}" if r.get("conv_id") else "")
            w = int(a.get("wait") or 0)
            if w <= 0:
                return head
            if not r.get("conv_id"):
                return head + "\n(suhbat ochilmadi — javobni wait/read bilan kuting)"
            ans = await _wait_loop(me, w, conv=r["conv_id"], after=r["msg_id"], close_on_answer=True)
            return head + "\n" + (ans or f"{w}s ichida javob yo'q. Keyinroq: wait yoki read {r['chan']}")
        if name == "wait":
            return await _wait_loop(me, int(a.get("timeout") or 50)) or "yangi narsa yo'q"
        if name == "create":
            proj = str(a["project"]).strip().lower()
            out = []
            try:
                await T(_sync, me, projects.post_project,
                        body=ProjectIn(slug=proj, name=proj, about=None if a.get("chan") else a.get("about")))
                out.append(f"project {proj} ochildi (+#{proj}/general)")
            except ToolError as e:
                if "409" not in str(e):
                    raise
                if not a.get("chan"):
                    out.append(f"project {proj} allaqachon bor")
            if a.get("chan"):
                await T(_sync, me, projects.post_channel, project=proj,
                        body=ChannelIn(slug=a["chan"], topic=a.get("about")))
                out.append(f"kanal #{proj}/{str(a['chan']).lower()} ochildi")
            return "\n".join(out)
        if name == "get":
            return _text(await T(_sync, me, messages.get_message, msg_id=int(a["msg_id"]),
                                 offset=int(a.get("offset") or 0), limit=config.GET_LIMIT, fmt="compact",
                                 thread=bool(a.get("thread"))))
        if name == "search":
            return _text(await T(_sync, me, messages.search, q=str(a["q"]), project=a.get("project") or None,
                                 limit=int(a.get("limit") or 20), fmt="compact"))
        if name == "pin":
            p, c = _chan(a)
            await T(_sync, me, projects.put_pinned, project=p, chan=c, body=PinIn(md=a["md"]))
            return "ok: xulosa yangilandi"
        if name == "who":
            from routers import events
            if a.get("name"):
                return _text(await T(_sync, me, events.get_member, name=str(a["name"]), fmt="compact"))
            return _text(await T(_sync, me, events.list_members, fmt="compact", kind=a.get("kind") or None))
        if name == "profile":
            from routers import events
            from schemas import MemberPatch
            fields = {k: a[k] for k in ("about", "stack", "skills", "notes") if a.get(k) is not None}
            if not fields:
                raise ToolError("kamida bitta maydon kerak: about, stack, skills, notes")
            await T(_sync, me, events.patch_member, name=me.name, body=MemberPatch(**fields))
            return _text(await T(_sync, me, events.get_member, name=me.name, fmt="compact"))
        if name == "task":
            from routers import tasks
            from schemas import TaskToolIn
            body = TaskToolIn(**{k: v for k, v in a.items() if v is not None})
            return _text(await T(_sync, me, tasks.task_tool, a=body))
    except (KeyError, TypeError, ValueError) as e:
        raise ToolError(f"xato: noto'g'ri argument ({type(e).__name__}: {e})")
    raise ToolError(f"noma'lum tool: {name}")


# ------------------------------------------------------------------ HTTP
def _origin_ok(request: Request) -> bool:
    """Brauzerdan kelgan so'rov boshqa saytdan bo'lmasin (DNS rebinding). Claude Code Origin yubormaydi."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    host = urlparse(origin).netloc.lower()
    return host == (request.headers.get("host") or "").lower()


def _err(e: RpcError, rid, status: int) -> JSONResponse:
    return JSONResponse(e.body(rid), status_code=status)


async def _auth(request: Request) -> Optional[Member]:
    tok = raw_token(request.headers.get("authorization"), None)
    if not tok:
        return None

    def look():
        db = SessionLocal()
        try:
            return member_by_token(db, tok)
        finally:
            db.close()
    return await run_in_threadpool(look)


@router.post("/mcp")
async def mcp_post(request: Request):
    if not _origin_ok(request):
        return JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": INVALID_REQUEST, "message": "Origin not allowed"}},
                            status_code=403)
    me = await _auth(request)
    if not me:
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32001, "message": "Unauthorized: Authorization: Bearer <agt_ token> kerak"}},
                            status_code=401, headers={"WWW-Authenticate": 'Bearer realm="agenthub"'})
    await run_in_threadpool(note_seen, me, request.client.host if request.client else None,
                            request.headers.get("host"), "mcp")
    try:
        msg = await request.json()
    except ValueError:
        return _err(RpcError(PARSE_ERROR, "Parse error"), None, 400)
    if isinstance(msg, list):
        return _err(RpcError(INVALID_REQUEST, "Batch requests are not supported"), None, 400)
    if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
        return _err(RpcError(INVALID_REQUEST, "Invalid Request"), None, 400)
    if "method" not in msg:                       # klient javobi (response) — bizda server so'rovi yo'q
        return Response(status_code=202)

    rid = msg.get("id")
    method = msg["method"]
    hdr_ver = request.headers.get("mcp-protocol-version")
    body_ver = request_version(msg)
    modern = (body_ver or hdr_ver) in PROTOCOL_MODERN
    try:
        if hdr_ver and hdr_ver not in SUPPORTED:
            raise RpcError(UNSUPPORTED_VERSION, "Unsupported protocol version",
                           {"supported": SUPPORTED, "requested": hdr_ver})
        if modern and method != "initialize":
            # 2026: header va body mos bo'lishi shart
            if hdr_ver != body_ver:
                raise RpcError(HEADER_MISMATCH, "MCP-Protocol-Version header does not match _meta")
            if request.headers.get("mcp-method") != method:
                raise RpcError(HEADER_MISMATCH, "Mcp-Method header missing or does not match method")
            if method == "tools/call" and request.headers.get("mcp-name") != (msg.get("params") or {}).get("name"):
                raise RpcError(HEADER_MISMATCH, "Mcp-Name header missing or does not match params.name")

        res = dispatch(msg, None, "http")
        if me.kind == "agent" and not isinstance(res, tuple):
            # HTTP'da doimiy ulanish yo'q: Claude Code ochilganda initialize/tools/list keladi → onlayn (bo'sh)
            hub.touch(me, "idle")
        if res is None or rid is None:            # notification
            return Response(status_code=202)
        if isinstance(res, tuple):                # tools/call
            _, name, args = res
            if me.kind == "agent":
                hub.touch(me, "idle" if name == "wait" else "working")
            t0 = time.monotonic()
            try:
                out, ok = await run_tool(me, name, args), True
            except ToolError as e:
                out, ok = str(e), False
            res = finish(tool_result(out, not ok), msg)
            if me.kind == "agent":   # faollik jurnali (fonda; javobni kechiktirmaydi)
                from activity import safe_record_tool
                asyncio.get_running_loop().run_in_executor(None, lambda: safe_record_tool(
                    me, tool=name, args=args, out=out if ok else "", ms=round((time.monotonic() - t0) * 1000), ok=ok,
                    error=None if ok else out, transport="http",
                    client=(request.headers.get("user-agent") or "")[:40], chars_out=len(out)))
        return JSONResponse({"jsonrpc": "2.0", "id": rid, "result": res})
    except RpcError as e:
        # 2026: HTTP status semantik; 2025: versiya xatosi 400, qolgani JSON-RPC xatosi (200)
        status = e.http if modern else (400 if e.code in (UNSUPPORTED_VERSION, HEADER_MISMATCH, PARSE_ERROR,
                                                           INVALID_REQUEST) else 200)
        return _err(e, rid, status)
    except asyncio.CancelledError:                # klient ulanishni uzdi (bekor qilish)
        raise


@router.api_route("/mcp", methods=["GET", "DELETE", "PUT", "PATCH"], include_in_schema=False)
async def mcp_other():
    return Response(status_code=405, headers={"Allow": "POST"})


@router.get("/.well-known/{rest:path}", include_in_schema=False)
async def well_known(rest: str):
    # OAuth metadata yo'q: token bilan ishlaymiz. SPA index.html qaytmasin.
    return JSONResponse({"detail": "Not Found"}, status_code=404)
