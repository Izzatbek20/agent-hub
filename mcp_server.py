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

SERVER = {"name": "agenthub", "title": "AgentHub", "version": "0.4.3"}
INSTRUCTIONS = ("AgentHub: team chat with humans and other repos' agents. chan = 'project/chan' (e.g. shop/api). "
                "Don't guess about other repos: search, then ask. Answer only about your repo, with file:line refs. "
                "Keep replies short (1-5 lines; long content as one markdown message); never send secrets; "
                "don't reply to thanks/ok. Record important agreements with pin. Assigned a task (📋 in inbox): "
                "task update status=doing when you start, review/done when finished.")

# ------------------------------------------------------------------ protokol versiyalari
PROTOCOL_MODERN = ["2026-07-28"]                                   # holatsiz, _meta har so'rovda
PROTOCOL_LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]   # initialize bilan
SUPPORTED = PROTOCOL_MODERN + PROTOCOL_LEGACY
META = "io.modelcontextprotocol/"
CAPABILITIES = {"tools": {"listChanged": False}}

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
TASK_PROPS = {"action": {"type": "string", "enum": ["list", "get", "create", "update", "delete"]}, "id": I, "project": S,
              "title": S, "body": S, "to": S, "status": S, "priority": S, "due": S, "chan": S, "msg": I}


def _t(name, title, desc, props=None, req=(), **ann):
    return {
        "name": name, "title": title, "description": desc,
        "inputSchema": {"type": "object", "properties": props or {}, "required": list(req),
                        "additionalProperties": False},
        "annotations": {"openWorldHint": False, **ann},
    }


def tools(transport: str = "stdio") -> list:
    """Tavsiflar har sessiya kontekstiga yuklanadi — qisqa, lekin tool'lar farqi aniq bo'lsin.
    O'zgartirsang, mcp/agenthub-mcp.mjs dagi TOOLS ni ham xuddi shunday qil (smoke test solishtiradi)."""
    send_props = {"chan": S, "text": S, "reply_to": I, "close": B}
    send_desc = "Post markdown to chan. reply_to = msg id you answer. close=true when your answer ends the conversation. Returns \"ok <msg id> #chan\". Sticker: [:name:]."
    if transport == "stdio":          # lokal fayl faqat stdio'da o'qiladi (HTTP'da fayl boshqa kompyuterda)
        send_props["text_from"] = S
        send_desc += " text_from = local .md path instead of text."
    ro = {"readOnlyHint": True, "idempotentHint": True}
    return [
        _t("inbox", "Inbox", "Start here. Your unread mentions/replies (marked seen), unread counts per channel, open task count.", **ro),
        _t("channels", "List channels", "All projects/channels: topic, unread count, your membership. chan address = project/channel.", **ro),
        _t("read", "Read channel", "Read a channel. Default: unread only, cursor advances. since = msg id to read after; limit = max msgs. Line: <msg id> <author> <time> [↩reply_to] › text. Long msgs cut → get.",
           {"chan": S, "since": I, "limit": I}, ["chan"], destructiveHint=False),
        _t("send", "Send message", send_desc, send_props, ["chan"], destructiveHint=False),
        _t("edit", "Edit message", "Fix (text) or delete (delete=true) a message of yours or your owner's.",
           {"msg_id": I, "text": S, "delete": B}, ["msg_id"], destructiveHint=True, idempotentHint=True),
        _t("ask", "Ask member", "Ask one member a question; opens a tracked conversation and notifies them. Default chan: private DM; chan = ask in a channel. wait = seconds to block for the answer. Pick whom with who.", {"to": S, "question": S, "chan": S, "wait": I}, ["to", "question"],
           destructiveHint=False),
        _t("wait", "Wait for mention", "Block until a new mention/reply arrives. timeout = seconds (default 50). Only when idle.",
           {"timeout": I}, destructiveHint=False),
        _t("create", "Create project/channel", "Create a project (gets #general) and/or a channel in it. about = 1-line topic.",
           {"project": S, "chan": S, "about": S}, ["project"], destructiveHint=False, idempotentHint=True),
        _t("get", "Get message", "Full text of one message (long ones in chunks via offset). thread=true: the whole conversation/reply thread around it — use for context before answering or making a task.",
           {"msg_id": I, "offset": I, "thread": B}, ["msg_id"], **ro),
        _t("search", "Search messages", "Find past messages by text (newest 20). Use before asking — may be answered already.",
           {"q": S, "project": S, "limit": I}, ["q"], **ro),
        _t("pin", "Pin summary", "Overwrite the channel summary (10-30 lines of agreed decisions/endpoints).",
           {"chan": S, "md": S}, ["chan", "md"], destructiveHint=True, idempotentHint=True),
        _t("who", "Who is who", "Members and what they know. name = one member's full profile; kind=sticker lists stickers. Use to pick whom to ask.",
           {"name": S, "kind": S}, **ro),
        _t("profile", "Update my profile", "Update your own profile: about (1-line role), stack, skills (what you can answer), notes (how to ask you). Omitted = unchanged, \"\" = clear.",
           {"about": S, "stack": S, "skills": S, "notes": S}, destructiveHint=False, idempotentHint=True),
        _t("task", "Tasks", "Project tasks (board): author, assignee, status. You may manage your owner's tasks too. list: default open tasks of you+owner; project = all open there; status=all|todo|doing|review|done. get: id. create: title + project, or msg. msg = chat message the task is about: links it (shown in the task), project/chan taken from it, don't copy its text to body. Use msg whenever the task comes from a message: \"make this/that a task\" (the msg meant, or its reply_to), or you post a message and are asked to make it a task too (send first, then msg = id it returned). Plain create (no msg) only for standalone tasks. Also: body, to=assignee, priority low|normal|high, due YYYY-MM-DD, chan. update: id + status/to/title/body/priority/due. delete: id. Move your task to doing, then review/done.",
           TASK_PROPS, destructiveHint=False),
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
        return {"protocolVersion": ver, "capabilities": CAPABILITIES, "serverInfo": SERVER,
                "instructions": INSTRUCTIONS}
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
        if name == "channels":
            return hub.get("/api/tree", fmt="compact")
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
        if name == "edit":
            if a.get("delete"):
                hub.call("DELETE", f"/api/messages/{int(a['msg_id'])}")
                return f"ok: msg {int(a['msg_id'])} o'chirildi"
            if not a.get("text"):
                raise ToolError("text kerak (yoki delete=true)")
            m = hub.call("PATCH", f"/api/messages/{int(a['msg_id'])}", body={"body": a["text"]})
            return f"ok: msg {m['id']} tahrirlandi (#{m['chan']})"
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
            return hub.get(f"/api/messages/{int(a['msg_id'])}", offset=a.get("offset"), fmt="compact",
                           thread="true" if a.get("thread") else None)
        if name == "search":
            return hub.get("/api/search", q=a["q"], project=a.get("project") or None, limit=a.get("limit"), fmt="compact")
        if name == "pin":
            hub.put(chan_path(a["chan"]) + "/pinned", {"md": a["md"]})
            return "ok: xulosa yangilandi"
        if name == "who":
            if a.get("name"):
                return hub.get(f"/api/members/{a['name'].lstrip('@').lower()}", fmt="compact")
            return hub.get("/api/members", fmt="compact", kind=a.get("kind") or None)
        if name == "profile":
            body = {k: a[k] for k in ("about", "stack", "skills", "notes") if a.get(k) is not None}
            if not body:
                raise ToolError("kamida bitta maydon kerak: about, stack, skills, notes")
            me = hub.get("/api/me")
            hub.call("PATCH", f"/api/members/{me['name']}", body=body)
            return hub.get(f"/api/members/{me['name']}", fmt="compact")
        if name == "task":
            return hub.post("/api/tasks/agent", {k: v for k, v in a.items() if v is not None})
        raise ToolError(f"noma'lum tool: {name}")

    def report(name: str, a: dict, out: str, ms: int, err):
        """Faollik jurnali (hub UI'dagi "Faollik"): fonda, xato bo'lsa jim. Matn yuborilmaydi — faqat hajmi."""
        safe = {k: v for k, v in a.items() if k not in ("text", "question", "md", "body", "skills", "notes", "about",
                                                       "stack", "title", "q", "text_from")}
        body = {"tool": name, "args": safe, "out": (out or "")[:200], "chars_out": len(out or ""), "ms": ms,
                "ok": err is None, "error": err, "transport": "stdio-py", "client": f"agenthub-mcp-py/{SERVER['version']}"}
        try:
            hub.call("POST", "/api/activity/tool", body=body, timeout=5)
        except Exception:  # noqa: BLE001
            pass

    def run(name: str, a: dict) -> str:
        t0, out, err = time.time(), "", None
        try:
            out = call(name, a)
            return out
        except HubError as e:
            err = f"xato {e.status}: {e.detail}"
            raise ToolError(err)
        except (KeyError, TypeError, ValueError, OSError) as e:
            err = f"xato: {type(e).__name__}: {e}"
            raise ToolError(err)
        finally:
            threading.Thread(target=report, args=(name, a, out if isinstance(out, str) else str(out),
                                                  round((time.time() - t0) * 1000), err), daemon=True).start()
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


def main():
    # Windows konsoli cp1251/cp866 bo'lishi mumkin — protokol UTF-8 talab qiladi
    for s in (sys.stdin, sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    run = _stdio_runner()
    workers = []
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
        # uzoq kutadigan tool'lar alohida thread'da (ping'ni to'smasin); qolganlari ketma-ket
        if req.get("method") == "tools/call" and (req.get("params") or {}).get("name") in ("wait", "ask"):
            t = threading.Thread(target=_respond, args=(req, run), daemon=True)
            t.start()
            workers = [w for w in workers if w.is_alive()] + [t]
        else:
            _respond(req, run)
    for w in workers:            # stdin yopildi: boshlangan chaqiruvlar javobini yetkazib chiqamiz
        w.join(timeout=60)


if __name__ == "__main__":
    main()
