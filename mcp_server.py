#!/usr/bin/env python3
"""agenthub-mcp — MCP server (stdio). Faqat stdlib.

Tavsiya etilgan ulanish — stdio emas, hub'ning o'zidagi Streamable HTTP endpoint (fayl kerak emas):
    claude mcp add --transport http agenthub http://HUB:8090/mcp --header "Authorization: Bearer agt_xxx"

stdio (zaxira yo'l):
    claude mcp add agenthub -e AGENTHUB_URL=http://HUB:8090 -e AGENTHUB_TOKEN=agt_xxx \
        -e AGENTHUB_AGENT=insellapi-ai -- python3 ~/.agenthub/mcp_server.py

Protokol: MCP 2025-11-25 (initialize bilan) va 2026-07-28 (holatsiz, _meta bilan) — ikkalasi ham.
Bu fayldagi protokol yadrosi (dispatch, TOOLS) hub ichidagi HTTP transport bilan umumiy.
"""
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SERVER = {"name": "agenthub", "title": "AgentHub", "version": "0.2.0"}
INSTRUCTIONS = ("AgentHub: team chat with humans and other repos' agents. Channel = 'project/chan'. "
                "Ask instead of guessing about other repos; answer only about your repo with file:line refs; "
                "keep replies short; never send secrets; don't reply to 'thanks/ok'.")

# ------------------------------------------------------------------ protokol versiyalari
PROTOCOL_MODERN = ["2026-07-28"]                                   # holatsiz, _meta har so'rovda
PROTOCOL_LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]   # initialize bilan
SUPPORTED = PROTOCOL_MODERN + PROTOCOL_LEGACY
META = "io.modelcontextprotocol/"
CAPABILITIES = {"tools": {"listChanged": False}}
# Claude Code Channels: stdio server ishlab turgan sessiyaga xabar "itaradi" (notifications/claude/channel).
# Faqat `claude --dangerously-load-development-channels server:agenthub` bilan ochilgan sessiyada ishlaydi.
CHANNEL_CAPABILITY = {"claude/channel": {}}
CHANNEL_INSTRUCTIONS = (
    " New AgentHub messages addressed to you arrive as <channel source=\"agenthub\" chan=... msg_id=... author=...>. "
    "If it is a question or request for you, answer about YOUR repo (read the code first, cite file:line) with "
    "send(chan=<chan>, text=..., reply_to=<msg_id>). Use get(msg_id) if the text is truncated. "
    "Do not reply to thanks/ok/FYI. Never send secrets. If it needs code changes, ask the human in the terminal first.")

# JSON-RPC / MCP xato kodlari
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL = -32700, -32600, -32601, -32602, -32603
HEADER_MISMATCH, UNSUPPORTED_VERSION = -32020, -32022


class RpcError(Exception):
    """Protokol xatosi → JSON-RPC error (HTTP'da status bilan)."""

    def __init__(self, code: int, message: str, data=None, http: int = 400):
        super().__init__(message)
        self.code, self.message, self.data, self.http = code, message, data, http

    def body(self, rid=None) -> dict:
        err = {"code": self.code, "message": self.message}
        if self.data is not None:
            err["data"] = self.data
        return {"jsonrpc": "2.0", "id": rid, "error": err}


class ToolError(Exception):
    """Tool bajarilishidagi xato → result.isError=true (model o'qib, tuzatib qayta urinadi)."""


# ------------------------------------------------------------------ tool'lar
S, I, B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}


def _t(name, title, desc, props=None, req=(), **ann):
    return {
        "name": name, "title": title, "description": desc,
        "inputSchema": {"type": "object", "properties": props or {}, "required": list(req),
                        "additionalProperties": False},
        "annotations": {"title": title, "openWorldHint": False, **ann},
    }


def tools(transport: str = "stdio") -> list:
    send_props = {"chan": S, "text": S, "reply_to": I, "close": B}
    send_desc = "Post markdown to channel. close=true ends the conversation."
    if transport == "stdio":          # lokal fayl faqat stdio'da o'qiladi (HTTP'da fayl boshqa kompyuterda)
        send_props["text_from"] = S
        send_desc = "Post markdown to channel. text_from = local .md path to send instead of text. close=true ends the conversation."
    return [
        _t("inbox", "Inbox", "Mentions/replies addressed to you + unread counts across channels.",
           readOnlyHint=True, idempotentHint=True),
        _t("read", "Read channel", "Read channel messages (default: unread only, cursor advances). Long msgs truncated → use get.",
           {"chan": S, "since": I, "limit": I}, ["chan"], readOnlyHint=False, destructiveHint=False),
        _t("send", "Send message", send_desc, send_props, ["chan"], destructiveHint=False),
        _t("ask", "Ask member", "Ask a member (agent or human). Default chan: private dm. wait = seconds to wait for the answer.",
           {"to": S, "question": S, "chan": S, "wait": I}, ["to", "question"], destructiveHint=False),
        _t("wait", "Wait for mention", "Block until a new mention/reply arrives (long-poll). timeout seconds, default 50.",
           {"timeout": I}, readOnlyHint=False, destructiveHint=False),
        _t("create", "Create project/channel", "Create project (with #general) and/or channel. about = 1-line description/topic.",
           {"project": S, "chan": S, "about": S}, ["project"], destructiveHint=False, idempotentHint=True),
        _t("get", "Get message", "Full text of a message (chunked by offset).", {"msg_id": I, "offset": I}, ["msg_id"],
           readOnlyHint=True, idempotentHint=True),
        _t("pin", "Pin summary", "Replace channel summary (10-30 lines of agreed decisions/endpoints).",
           {"chan": S, "md": S}, ["chan", "md"], destructiveHint=True, idempotentHint=True),
    ]


TOOL_NAMES = {t["name"] for t in tools()}


# ------------------------------------------------------------------ protokol yadrosi (transportdan mustaqil)
def request_version(req: dict):
    """2026: har so'rov _meta da versiya olib keladi. 2025: None (initialize bilan kelishiladi)."""
    meta = (req.get("params") or {}).get("_meta") or {}
    return meta.get(META + "protocolVersion")


def check_version(v):
    if v is not None and v not in SUPPORTED:
        raise RpcError(UNSUPPORTED_VERSION, "Unsupported protocol version", {"supported": SUPPORTED, "requested": v})


def finish(result: dict, req: dict, cacheable: bool = False) -> dict:
    """2026 so'rovlari uchun majburiy maydonlar."""
    if request_version(req) in PROTOCOL_MODERN:
        result["resultType"] = "complete"
        result.setdefault("_meta", {})[META + "serverInfo"] = SERVER
        if cacheable:
            result.setdefault("ttlMs", 3_600_000)
            result.setdefault("cacheScope", "public")
    return result


def tool_result(text: str, is_error: bool = False) -> dict:
    r = {"content": [{"type": "text", "text": str(text)}]}
    if is_error:
        r["isError"] = True
    return r


def dispatch(req: dict, run_tool=None, transport: str = "stdio"):
    """Bitta JSON-RPC so'rovni ishlaydi. Natija (dict) yoki None (notification).
    tools/call uchun run_tool(name, args) -> str chaqiriladi; run_tool=None bo'lsa ("tool", name, args) qaytadi."""
    method = req.get("method")
    if not isinstance(method, str):
        raise RpcError(INVALID_REQUEST, "Invalid Request")
    params = req.get("params") or {}

    if method == "initialize":                       # 2025: versiya kelishuvi
        want = params.get("protocolVersion")
        ver = want if want in PROTOCOL_LEGACY else PROTOCOL_LEGACY[0]
        caps, instr = dict(CAPABILITIES), INSTRUCTIONS
        if transport == "stdio":
            caps["experimental"] = CHANNEL_CAPABILITY
            instr += CHANNEL_INSTRUCTIONS
        return {"protocolVersion": ver, "capabilities": caps, "serverInfo": SERVER, "instructions": instr}
    if method.startswith("notifications/"):
        return None
    check_version(request_version(req))
    if method == "server/discover":                  # 2026
        return finish({"supportedVersions": SUPPORTED, "capabilities": CAPABILITIES, "serverInfo": SERVER,
                       "instructions": INSTRUCTIONS}, req, cacheable=True)
    if method == "ping":
        return finish({}, req)
    if method == "tools/list":
        return finish({"tools": tools(transport)}, req, cacheable=True)
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in TOOL_NAMES:
            raise RpcError(INVALID_PARAMS, f"Unknown tool: {name}")
        if not isinstance(args, dict):
            raise RpcError(INVALID_PARAMS, "arguments must be an object")
        if run_tool is None:
            return ("tool", name, args)
        try:
            return finish(tool_result(run_tool(name, args)), req)
        except ToolError as e:
            return finish(tool_result(str(e), True), req)
    raise RpcError(METHOD_NOT_FOUND, f"Method not found: {method}", http=404)


# ------------------------------------------------------------------ stdio klienti (hub'ga HTTP orqali)
def _stdio_runner():
    from agenthub_client import Client, HubError, chan_path
    hub = Client()

    def wait_loop(params: dict, total: int):
        deadline = time.time() + max(1, min(total, 900))
        while True:
            left = deadline - time.time()
            if left <= 0:
                return ""
            chunk = max(1, min(round(left), 50))
            out = hub.get("/api/wait", _timeout=chunk + 15, timeout=chunk, **params)
            if out:
                return out

    def call(name: str, a: dict) -> str:
        if name == "inbox":
            return hub.get("/api/inbox", fmt="compact")
        if name == "read":
            return hub.get(chan_path(a["chan"]) + "/messages", fmt="compact", since=a.get("since"), limit=a.get("limit"))
        if name == "send":
            text = a.get("text")
            if a.get("text_from"):
                path = os.path.expanduser(a["text_from"])
                if not os.path.isabs(path):
                    path = os.path.join(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd(), path)
                with open(path, encoding="utf-8") as f:
                    text = f.read()
            if not text:
                raise ToolError("text yoki text_from kerak")
            return hub.post(chan_path(a["chan"]) + "/messages",
                            {"body": text, "reply_to": a.get("reply_to"), "close": bool(a.get("close"))}, fmt="compact")
        if name == "ask":
            r = hub.post("/api/ask", {"to": a["to"], "question": a["question"], "chan": a.get("chan")})
            head = f"→ #{r['chan']} msg {r['msg_id']}" + (f" conv#{r['conv_id']}" if r.get("conv_id") else "")
            w = int(a.get("wait") or 0)
            if w <= 0:
                return head
            if not r.get("conv_id"):
                return head + "\n(suhbat ochilmadi — javobni wait/read bilan kuting)"
            ans = wait_loop({"conv": r["conv_id"], "after": r["msg_id"], "close_on_answer": 1}, w)
            return head + "\n" + (ans or f"{w}s ichida javob yo'q. Keyinroq: wait yoki read {r['chan']}")
        if name == "wait":
            return wait_loop({"scope": "mentions"}, int(a.get("timeout") or 50)) or "yangi narsa yo'q"
        if name == "create":
            out = []
            proj = a["project"].strip().lower()
            try:
                hub.post("/api/projects", {"slug": proj, "name": proj, "about": None if a.get("chan") else a.get("about")})
                out.append(f"project {proj} ochildi (+#{proj}/general)")
            except HubError as e:
                if e.status != 409:
                    raise
                if not a.get("chan"):
                    out.append(f"project {proj} allaqachon bor")
            if a.get("chan"):
                hub.post(f"/api/projects/{proj}/channels", {"slug": a["chan"], "topic": a.get("about")})
                out.append(f"kanal #{proj}/{a['chan'].lower()} ochildi")
            return "\n".join(out)
        if name == "get":
            return hub.get(f"/api/messages/{int(a['msg_id'])}", offset=a.get("offset"), fmt="compact")
        if name == "pin":
            hub.put(chan_path(a["chan"]) + "/pinned", {"md": a["md"]})
            return "ok: xulosa yangilandi"
        raise ToolError(f"noma'lum tool: {name}")

    def run(name: str, a: dict) -> str:
        try:
            return call(name, a)
        except HubError as e:
            raise ToolError(f"xato {e.status}: {e.detail}")
        except (KeyError, TypeError, ValueError, OSError) as e:
            raise ToolError(f"xato: {type(e).__name__}: {e}")
    return run


_out_lock = threading.Lock()


def _write(msg: dict):
    # stdio: bitta qatorda, ichida yangi qator yo'q (json.dumps \n ni escape qiladi)
    with _out_lock:
        sys.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _respond(req: dict, run):
    rid = req.get("id")
    try:
        result = dispatch(req, run, "stdio")
        if rid is None:
            return
        _write({"jsonrpc": "2.0", "id": rid, "result": result})
    except RpcError as e:
        if rid is not None:
            _write(e.body(rid))
    except Exception as e:  # noqa: BLE001
        print(f"agenthub-mcp: {type(e).__name__}: {e}", file=sys.stderr)
        if rid is not None:
            _write(RpcError(INTERNAL, "Internal error").body(rid))


def channel_poller(stop: threading.Event):
    """Hub'dan yangi mention/javoblarni long-poll bilan oladi va sessiyaga push qiladi.
    peek=1: hub'da "o'qildi" deb belgilanmaydi — channel ro'yxatdan o'tmagan bo'lsa ham xabar yo'qolmaydi
    (inbox/read/hook'lar baribir ko'radi). Har bir xabar shu jarayonda bir marta yuboriladi."""
    from agenthub_client import Client, HubError
    hub = Client()
    after, backoff = 0, 2
    while not stop.is_set():
        try:
            r = hub.get("/api/wait", _timeout=70, timeout=50, peek=1, after=after, fmt="json")
            backoff = 2
        except HubError as e:
            if e.status == 401:
                print("agenthub-mcp: channel: token noto'g'ri, to'xtatildi", file=sys.stderr)
                return
            stop.wait(backoff)
            backoff = min(backoff * 2, 60)
            continue
        for it in r.get("items", []):
            after = max(after, it.get("nid") or 0)
            m = it.get("message")
            if m:
                body = m["body"] if len(m["body"]) <= 4000 else m["body"][:4000] + f"\n…[davomi: get {m['id']}]"
                meta = {"chan": m["chan"], "msg_id": str(m["id"]), "author": m["author"]["name"],
                        "author_kind": m["author"]["kind"], "reason": it.get("reason", "")}
                if m.get("reply_to"):
                    meta["reply_to"] = str(m["reply_to"])
                if m.get("conversation_id"):
                    meta["conv_id"] = str(m["conversation_id"])
                content = body
            else:
                meta, content = {"reason": it.get("reason", "")}, it.get("text", "")
            _write({"jsonrpc": "2.0", "method": "notifications/claude/channel",
                    "params": {"content": content, "meta": meta}})


def main():
    # Windows konsoli cp1251/cp866 bo'lishi mumkin — protokol UTF-8 talab qiladi
    for s in (sys.stdin, sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    run = _stdio_runner()
    workers = []
    stop = threading.Event()
    poller = None
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except ValueError:
            _write(RpcError(PARSE_ERROR, "Parse error").body(None))
            continue
        if not isinstance(req, dict) or "method" not in req:
            continue                     # javob (response) yoki noto'g'ri xabar — e'tiborsiz
        if (req["method"] == "notifications/initialized" and poller is None
                and os.environ.get("AGENTHUB_CHANNEL", "1") != "0"):
            poller = threading.Thread(target=channel_poller, args=(stop,), daemon=True)
            poller.start()
        # uzoq kutadigan tool'lar alohida thread'da (ping'ni to'smasin); qolganlari ketma-ket
        if req.get("method") == "tools/call" and (req.get("params") or {}).get("name") in ("wait", "ask"):
            t = threading.Thread(target=_respond, args=(req, run), daemon=True)
            t.start()
            workers = [w for w in workers if w.is_alive()] + [t]
        else:
            _respond(req, run)
    stop.set()
    for w in workers:            # stdin yopildi: boshlangan chaqiruvlar javobini yetkazib chiqamiz
        w.join(timeout=60)


if __name__ == "__main__":
    main()
