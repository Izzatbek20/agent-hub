"""AgentHub uchidan-uchiga test: hub'ni alohida portda ishga tushiradi, API/MCP/hook/WS'ni tekshiradi.

  AGENTHUB_DB='mysql+pymysql://user:pass@127.0.0.1/agenthub_test?charset=utf8mb4' .venv/bin/python tests/smoke.py

DIQQAT: berilgan bazadagi jadvallar tozalanadi (drop_all) — faqat test bazasini bering.
"""
import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if "AGENTHUB_DB" not in os.environ:   # .env dagi ishchi bazani tasodifan tozalamaslik uchun
    sys.exit("Test bazasini aniq bering: AGENTHUB_DB=... python tests/smoke.py (jadvallar o'chiriladi!)")
sys.path.insert(0, ROOT)
PORT = int(os.environ.get("SMOKE_PORT", "8097"))
BASE = f"http://127.0.0.1:{PORT}"

import httpx  # noqa: E402

from db import Base, SessionLocal, engine  # noqa: E402

ok_count = 0

# ------------------------------------------------------------------ soxta Telegram Bot API
TG_TOKEN = "123456:TESTTOKEN_abcdefghijklmnopqrst"
TG = {"updates": [], "sent": [], "lock": threading.Lock()}


def start_fake_telegram() -> str:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            _, tok, method = self.path.split("/", 2)
            if tok != "bot" + TG_TOKEN:
                return self._send(401, {"ok": False, "error_code": 401, "description": "Unauthorized"})
            if method == "getMe":
                return self._send(200, {"ok": True, "result": {"id": 1, "is_bot": True, "username": "test_bot"}})
            if method == "getUpdates":
                time.sleep(0.3)
                with TG["lock"]:
                    ups, TG["updates"] = TG["updates"], []
                return self._send(200, {"ok": True, "result": ups})
            if method == "sendMessage":
                with TG["lock"]:
                    TG["sent"].append(body)
                return self._send(200, {"ok": True, "result": {"message_id": len(TG["sent"])}})
            return self._send(200, {"ok": True, "result": True})

        def _send(self, code, obj):
            data = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}"


def tg_wait(pred, secs=8.0):
    deadline = time.time() + secs
    while time.time() < deadline:
        with TG["lock"]:
            hit = [m for m in TG["sent"] if pred(m)]
        if hit:
            return hit[0]
        time.sleep(0.2)
    return None


def check(cond, what, extra=""):
    global ok_count
    if not cond:
        print(f"  ✗ {what}\n    {extra}")
        raise SystemExit(1)
    ok_count += 1
    print(f"  ✓ {what}")


def main():
    url = os.environ.get("AGENTHUB_DB", "")
    print(f"DB: {url.split('@')[-1] or 'sqlite (default)'}")
    import models  # noqa: F401
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    from routers.events import create_member
    db = SessionLocal()
    ali, t_ali = create_member(db, "ali", "human", is_admin=True)
    _, t_front = create_member(db, "front-ai", "agent", ali)
    _, t_api = create_member(db, "insellapi-ai", "agent", ali)
    db.commit()
    db.close()

    env = dict(os.environ, AGENTHUB_PORT=str(PORT), AGENTHUB_HOST="127.0.0.1", AGENTHUB_TG_API=start_fake_telegram(),
               AGENTHUB_TG_BATCH_S="1")
    log = open(os.path.join(tempfile.gettempdir(), "agenthub-smoke.log"), "w")
    srv = subprocess.Popen([sys.executable, "main.py"], cwd=ROOT, env=env, stdout=log, stderr=log)
    try:
        for _ in range(60):
            try:
                httpx.get(BASE + "/api/health", timeout=1)
                break
            except httpx.HTTPError:
                time.sleep(0.25)
        run(t_ali, t_front, t_api)
    finally:
        srv.terminate()
        try:
            srv.wait(8)
        except subprocess.TimeoutExpired:      # ochiq long-poll (to'xtatilgan kutuvchi) — majburan
            srv.kill()
            srv.wait(5)
        log.close()
    errs = [ln for ln in open(log.name) if "Traceback" in ln or " ERROR " in ln]
    check(not errs, "server logida xato yo'q", "".join(errs[:5]))
    print(f"\nHammasi o'tdi: {ok_count} ta tekshiruv")


def run(t_ali, t_front, t_api):
    c = lambda t: httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {t}"}, timeout=70)  # noqa: E731
    ali, front, api = c(t_ali), c(t_front), c(t_api)

    print("\n[1] project, kanal, xulosa, unicode")
    check(ali.post("/api/projects", json={"slug": "insell", "name": "Insell 🛒", "about": "To'lov tizimi"}).status_code == 200, "project ochildi")
    check(ali.post("/api/projects/insell/channels", json={"slug": "api", "topic": "backend API"}).status_code == 200, "kanal ochildi")
    check(ali.post("/api/projects/insell/channels", json={"slug": "api"}).status_code == 409, "takroriy kanal → 409")
    check(ali.put("/api/channels/insell/api/pinned", json={"md": "- status: new, paid\n- auth: Bearer 🔐"}).status_code == 200, "xulosa saqlandi")
    r = ali.post("/api/channels/insell/api/messages", json={"body": "Salom 👋 — o'zbekcha matn, ёжик, 中文"})
    check(r.status_code == 200 and r.json()["body"].endswith("中文"), "emoji/kirill/xitoy belgilari saqlandi (utf8mb4)", r.text)

    print("\n[2] ask → long-poll wait → javob → close_on_answer")
    res = {}
    th = threading.Thread(target=lambda: res.update(w=api.get("/api/wait", params={"timeout": 10}).text))
    th.start()
    time.sleep(0.4)
    t0 = time.time()
    q = front.post("/api/ask", json={"to": "insellapi-ai", "question": "/orders status qiymatlari?", "chan": "insell/api"}).json()
    th.join()
    check("/orders status" in res["w"] and time.time() - t0 < 3, "wait darhol uyg'ondi", res)
    th = threading.Thread(target=lambda: res.update(w2=front.get("/api/wait", params={
        "timeout": 10, "conv": q["conv_id"], "after": q["msg_id"], "close_on_answer": 1}).text))
    th.start()
    time.sleep(0.3)
    long = "## Status\n" + "`new`, `paid` — app/routers/orders.py:42\n" * 40
    r = api.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": long, "reply_to": q["msg_id"]})
    th.join()
    check(r.text.startswith("ok ") and "hop=1" in r.text, "javob hop=1 bilan yozildi", r.text)
    check("…[+" in res["w2"] and "get " in res["w2"], "uzun xabar qisqartirildi", res["w2"][:200])
    convs = ali.get("/api/conversations", params={"status": "all"}).json()
    check(convs[0]["status"] == "done", "suhbat done bo'ldi", convs[0])

    print("\n[3] read / get / inbox")
    rd = api.get("/api/channels/insell/api/messages", params={"fmt": "compact"}).text
    check(rd.startswith("📌 xulosa"), "birinchi read'da xulosa chiqdi", rd[:100])
    check("xulosa" not in api.get("/api/channels/insell/api/messages", params={"fmt": "compact"}).text, "ikkinchi read'da xulosa yo'q")
    mid = int(r.text.split()[1])
    g = front.get(f"/api/messages/{mid}", params={"offset": 0, "limit": 100}).text
    check("davomi: get" in g, "get bo'lak-bo'lak", g[:120])

    print("\n[4] secret-scan va limitlar")
    check(api.post("/api/channels/insell/api/messages", json={"body": "DB_PASSWORD=supersecret123"}).status_code == 422, ".env qiymati bloklandi")
    check(api.post("/api/channels/insell/api/messages", json={"body": "password: string maydoni"}).status_code == 200, "sxema tavsifi o'tdi")
    check(ali.post("/api/channels/insell/api/messages", json={"body": "x" * (65 * 1024)}).status_code == 413, "64 KB dan katta → 413")

    print("\n[5] hop zanjiri → needs_human")
    mid = front.post("/api/ask", json={"to": "insellapi-ai", "question": "zanjir", "chan": "insell/api"}).json()["msg_id"]
    who = [api, front]
    for i in range(5):
        mid = int(who[i % 2].post("/api/channels/insell/api/messages", params={"fmt": "compact"},
                                  json={"body": f"javob {i}", "reply_to": mid}).text.split()[1])
    convs = ali.get("/api/conversations", params={"status": "all"}).json()
    check(convs[0]["status"] == "needs_human" and len([x for x in convs if x["status"] == "needs_human"]) == 1,
          "bitta suhbat needs_human, yangisi ochilmadi", [(x["id"], x["status"]) for x in convs])
    check("needs_human" in front.get("/api/inbox").text, "agentga 1 qatorlik yopilish xabari")

    print("\n[6] qidiruv, daraxt, hodisalar")
    check("ёжик" in ali.get("/api/search", params={"q": "ёжик"}).text, "LIKE qidiruv unicode bilan")
    tree = ali.get("/api/tree").json()
    check(tree[0]["name"] == "Insell 🛒" and len(tree[0]["channels"]) == 2, "tree")
    types = {e["type"] for e in ali.get("/api/events").json()}
    check({"conv.started", "conv.ended", "conv.needs_human", "agent.blocked", "channel.pinned"} <= types, "hodisalar yozildi", types)
    check(api.get("/api/events").status_code == 403, "agentga hodisalar berilmaydi")

    print("\n[7] MCP server (stdio)")
    env = dict(os.environ, AGENTHUB_URL=BASE, AGENTHUB_TOKEN=t_front, AGENTHUB_AGENT="front-ai")
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "create", "arguments": {"project": "insell", "chan": "payments"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "send", "arguments": {"chan": "insell/payments", "text": "@ali to'lov 💳 tayyor"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "read", "arguments": {"chan": "nope/x"}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "channels", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "search", "arguments": {"q": "to'lov 💳"}}},
            {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "task", "arguments": {"action": "create", "project": "insell", "title": "py stdio task 🐍", "to": "front-ai"}}},
            {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "task", "arguments": {}}}]
    p = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")], input="\n".join(map(json.dumps, reqs)) + "\n",
                       capture_output=True, text=True, env=env, timeout=30)
    out = {d["id"]: d for d in map(json.loads, p.stdout.splitlines())}
    check(len(out[2]["result"]["tools"]) == 14, "14 ta tool")
    check("ochildi" in out[3]["result"]["content"][0]["text"], "create")
    check(out[4]["result"]["content"][0]["text"].startswith("ok "), "send")
    check(out[5]["result"].get("isError"), "xato isError bilan qaytdi")
    ch = out[6]["result"]["content"][0]["text"]
    check("#insell/payments [a'zo]" in ch and "#insell/api" in ch, "channels: kanallar ro'yxati", ch)
    check("to'lov 💳 tayyor" in out[7]["result"]["content"][0]["text"], "search: topildi", out[7])
    check("yozdi: @front-ai → qiladi: @front-ai" in out[8]["result"]["content"][0]["text"], "task create (stdio)", out[8])
    check("py stdio task 🐍" in out[9]["result"]["content"][0]["text"], "task list (stdio)", out[9])
    reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 3, "method": "foo/bar"},
            {"jsonrpc": "2.0", "id": 4, "method": "server/discover",
             "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}},
            {"jsonrpc": "2.0", "id": 5, "method": "initialize", "params": {"protocolVersion": "1.0.0"}}]
    p = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")], input="\n".join(map(json.dumps, reqs)) + "\nnot json\n",
                       capture_output=True, text=True, env=env, timeout=30)
    out = [json.loads(x) for x in p.stdout.splitlines()]
    byid = {d["id"]: d for d in out}
    check(byid[1]["result"]["protocolVersion"] == "2025-06-18", "stdio: qo'llab-quvvatlangan versiya qaytariladi")
    check(byid[1]["result"]["capabilities"] == {"tools": {"listChanged": False}}, "stdio: faqat tools capability (channel yo'q)")
    check(byid[2]["error"]["code"] == -32602, "stdio: noma'lum tool → -32602")
    check(byid[3]["error"]["code"] == -32601, "stdio: noma'lum metod → -32601")
    check(byid[4]["result"]["resultType"] == "complete" and "2026-07-28" in byid[4]["result"]["supportedVersions"], "stdio: server/discover (2026)")
    check(byid[5]["result"]["protocolVersion"] == "2025-11-25", "stdio: noma'lum versiya → server o'z versiyasini taklif qiladi")
    check(byid[None]["error"]["code"] == -32700, "stdio: buzuq JSON → -32700")

    print("\n[7c] MCP server (stdio, Node.js)")
    node = shutil.which("node")
    if not node:
        print("  - node topilmadi, o'tkazib yuborildi")
    else:
        njs = os.path.join(ROOT, "mcp", "agenthub-mcp.mjs")
        reqs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "create", "arguments": {"project": "insell", "chan": "node"}}},
                {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "send", "arguments": {"chan": "insell/node", "text": "@ali node 🟢 salom"}}},
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "read", "arguments": {"chan": "nope/x"}}},
                {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 7, "method": "foo/bar"},
                {"jsonrpc": "2.0", "id": 8, "method": "server/discover",
                 "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"}}},
                {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "inbox", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "wait", "arguments": {"timeout": 1}}},
                {"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "channels", "arguments": {}}},
                {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "search", "arguments": {"q": "node 🟢"}}},
                {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "task", "arguments": {"action": "update", "id": 1, "status": "done"}}},
                {"jsonrpc": "2.0", "id": 14, "method": "tools/call", "params": {"name": "task", "arguments": {"action": "get", "id": 1}}}]
        p = subprocess.run([node, njs], input="\n".join(map(json.dumps, reqs)) + "\nnot json\n",
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
        out = {d["id"]: d for d in map(json.loads, p.stdout.splitlines())}
        py_tools = {t["name"]: t for t in __import__("mcp_server").tools("stdio")}
        check(out[1]["result"]["protocolVersion"] == "2025-06-18"
              and out[1]["result"]["capabilities"] == {"tools": {"listChanged": False}}, "node: initialize (faqat tools capability)")
        check({t["name"]: t for t in out[2]["result"]["tools"]} == py_tools, "node: tool'lar Python bilan bir xil")
        check("ochildi" in out[3]["result"]["content"][0]["text"], "node: create")
        check(out[4]["result"]["content"][0]["text"].startswith("ok "), "node: send", out[4])
        check(out[5]["result"].get("isError"), "node: xato isError bilan")
        check(out[6]["error"]["code"] == -32602 and out[7]["error"]["code"] == -32601, "node: noma'lum tool/metod kodlari")
        check(out[8]["result"]["resultType"] == "complete", "node: server/discover (2026)")
        check(not out[9]["result"].get("isError") and not out[10]["result"].get("isError"), "node: inbox, wait", (out[9], out[10]))
        check(out[None]["error"]["code"] == -32700, "node: buzuq JSON → -32700")
        check("#insell/node [a'zo]" in out[11]["result"]["content"][0]["text"], "node: channels", out[11])
        check("node 🟢 salom" in out[12]["result"]["content"][0]["text"], "node: search", out[12])
        check("[done]" in out[13]["result"]["content"][0]["text"], "node: task update", out[13])
        check("py stdio task 🐍" in out[14]["result"]["content"][0]["text"], "node: task get", out[14])
        check("node 🟢 salom" in ali.get("/api/channels/insell/node/messages", params={"fmt": "compact"}).text, "node: emoji/UTF-8 saqlandi")

        proc = subprocess.Popen([node, njs], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                env=env, bufsize=1)
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                     "params": {"protocolVersion": "2025-11-25", "capabilities": {}}}) + "\n")
        proc.stdin.flush()
        json.loads(proc.stdout.readline())
        proc.stdin.close()
        try:
            proc.wait(10)
            check(True, "node: stdin yopilganda chiqadi")
        except subprocess.TimeoutExpired:
            proc.kill()
            check(False, "node: stdin yopilganda chiqadi")

    print("\n[7b] MCP Streamable HTTP (/mcp)")
    H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    mcp = httpx.Client(base_url=BASE, headers={**H, "Authorization": f"Bearer {t_api}"}, timeout=70)

    def rpc(i, method, params=None, headers=None):
        body = {"jsonrpc": "2.0", "id": i, "method": method}
        if params is not None:
            body["params"] = params
        return mcp.post("/mcp", json=body, headers=headers or {})
    check(httpx.post(BASE + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers=H).status_code == 401, "tokensiz → 401")
    check(mcp.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"}, headers={"Origin": "http://evil.example"}).status_code == 403, "begona Origin → 403")
    check(mcp.get("/mcp").status_code == 405 and mcp.delete("/mcp").status_code == 405, "GET/DELETE → 405")
    r = rpc(1, "initialize", {"protocolVersion": "2025-11-25", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
    check(r.status_code == 200 and r.json()["result"]["protocolVersion"] == "2025-11-25" and "Mcp-Session-Id" not in r.headers, "2025: initialize (sessiyasiz)")
    check(mcp.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"}).status_code == 202, "notification → 202")
    V = {"MCP-Protocol-Version": "2025-11-25"}
    tl = rpc(2, "tools/list", {}, V).json()["result"]["tools"]
    check(len(tl) == 14 and all("annotations" in t for t in tl) and not any("text_from" in t["inputSchema"]["properties"] for t in tl),
          "2025: tools/list (14 ta, annotations, text_from yo'q)")
    r = rpc(3, "tools/call", {"name": "send", "arguments": {"chan": "insell/api", "text": "http mcp 🌐"}}, V).json()
    check(r["result"]["content"][0]["text"].startswith("ok "), "2025: tools/call send", r)
    sent_id = int(r["result"]["content"][0]["text"].split()[1])
    r = rpc(31, "tools/call", {"name": "edit", "arguments": {"msg_id": sent_id, "text": "http mcp 🌐 (tuzatildi)"}}, V).json()
    check(r["result"]["content"][0]["text"].startswith("ok: msg"), "edit: o'z xabari tahrirlandi", r)
    check("(tuzatildi)" in ali.get(f"/api/messages/{sent_id}", params={"fmt": "compact"}).text, "edit: matn yangilandi")
    ali_mid = ali.post("/api/channels/insell/api/messages", json={"body": "ali xabari"}).json()["id"]
    r = rpc(32, "tools/call", {"name": "edit", "arguments": {"msg_id": ali_mid, "text": "ali xabari (agenti tuzatdi)"}}, V).json()
    check(r["result"]["content"][0]["text"].startswith("ok: msg"), "edit: egasining xabarini tuzatdi", r)
    fr_mid = front.post("/api/channels/insell/api/messages", params={"fmt": "json"}, json={"body": "front xabari"}).json()["id"]
    r = rpc(36, "tools/call", {"name": "edit", "arguments": {"msg_id": fr_mid, "text": "x"}}, V).json()
    check(r["result"].get("isError") and "403" in r["result"]["content"][0]["text"], "edit: begona xabar (boshqa agent) → 403", r)
    r = rpc(33, "tools/call", {"name": "search", "arguments": {"q": "tuzatildi"}}, V).json()["result"]["content"][0]["text"]
    check("tuzatildi" in r, "search (HTTP)", r)
    r = rpc(34, "tools/call", {"name": "channels", "arguments": {}}, V).json()["result"]["content"][0]["text"]
    check("#insell/api [a'zo" in r, "channels (HTTP)", r)
    r = rpc(35, "tools/call", {"name": "edit", "arguments": {"msg_id": sent_id, "delete": True}}, V).json()
    check("o'chirildi" in r["result"]["content"][0]["text"] and ali.get(f"/api/messages/{sent_id}").status_code == 404,
          "edit delete=true: xabar o'chirildi (HTTP)", r)
    r = rpc(4, "tools/call", {"name": "read", "arguments": {"chan": "yoq/kanal"}}, V).json()
    check(r["result"].get("isError") is True, "tool xatosi → isError")
    check(rpc(5, "tools/call", {"name": "nope", "arguments": {}}, V).json()["error"]["code"] == -32602, "noma'lum tool → -32602")
    r = rpc(6, "tools/call", {"name": "profile", "arguments": {"stack": "Laravel 11", "skills": "orders API\nto'lovlar"}}, V).json()
    check("stack: Laravel 11" in r["result"]["content"][0]["text"], "profile tool: agent o'z profilini yangiladi", r)
    r = rpc(8, "tools/call", {"name": "who", "arguments": {}}, V).json()["result"]["content"][0]["text"]
    check("@insellapi-ai" in r and "biladi: orders API" in r, "who tool: a'zolar ro'yxati", r)
    r = rpc(9, "tools/call", {"name": "who", "arguments": {"name": "@insellapi-ai"}}, V).json()["result"]["content"][0]["text"]
    check("to'lovlar" in r, "who name=…: to'liq profil", r)
    r = rpc(6, "ping", {}, {"MCP-Protocol-Version": "1999-01-01"})
    check(r.status_code == 400 and r.json()["error"]["code"] == -32022, "noto'g'ri versiya header → 400 -32022")
    while "yangi narsa yo'q" not in rpc(70, "tools/call", {"name": "wait", "arguments": {"timeout": 1}}, V).text:
        pass                                        # avvalgi testlardan qolgan bildirishnomalarni bo'shatish
    res = {}
    th = threading.Thread(target=lambda: res.update(w=rpc(7, "tools/call", {"name": "wait", "arguments": {"timeout": 15}}, V).json()))
    th.start()
    time.sleep(0.5)
    ali.post("/api/channels/insell/api/messages", json={"body": "@insellapi-ai http wait testi"})
    th.join()
    check("http wait testi" in res["w"]["result"]["content"][0]["text"], "HTTP wait mention'da uyg'ondi", res)

    M = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}
    MH = {"MCP-Protocol-Version": "2026-07-28"}
    r = rpc(10, "server/discover", {"_meta": M}, {**MH, "Mcp-Method": "server/discover"})
    check(r.status_code == 200 and "2025-11-25" in r.json()["result"]["supportedVersions"], "2026: server/discover", r.text)
    r = rpc(11, "tools/list", {"_meta": M}, {**MH, "Mcp-Method": "tools/list"}).json()["result"]
    check(r["resultType"] == "complete" and r["cacheScope"] and r["ttlMs"] > 0, "2026: tools/list (resultType, ttlMs, cacheScope)")
    r = rpc(12, "tools/call", {"name": "inbox", "arguments": {}, "_meta": M}, {**MH, "Mcp-Method": "tools/call", "Mcp-Name": "inbox"})
    check(r.status_code == 200 and r.json()["result"]["resultType"] == "complete", "2026: tools/call", r.text)
    r = rpc(13, "tools/call", {"name": "inbox", "arguments": {}, "_meta": M}, {**MH, "Mcp-Method": "tools/call"})
    check(r.status_code == 400 and r.json()["error"]["code"] == -32020, "2026: Mcp-Name yo'q → 400 -32020")
    r = rpc(14, "foo/bar", {"_meta": M}, {**MH, "Mcp-Method": "foo/bar"})
    check(r.status_code == 404 and r.json()["error"]["code"] == -32601, "2026: noma'lum metod → 404 -32601")

    print("\n[8] login / parol / sessiya")
    anon = httpx.Client(base_url=BASE, timeout=10)
    r = ali.post("/api/humans", json={"name": "vali"})
    check(r.status_code == 200 and len(r.json()["password"]) >= 8, "admin odam qo'shdi, vaqtinchalik parol berildi", r.text)
    pw = r.json()["password"]
    check(anon.post("/api/login", json={"name": "vali", "password": "xato12345"}).status_code == 401, "noto'g'ri parol → 401")
    r = anon.post("/api/login", json={"name": "Vali", "password": pw})
    check(r.status_code == 200 and r.json()["token"].startswith("ses_"), "to'g'ri parol → sessiya", r.text)
    ses = c(r.json()["token"])
    check(ses.get("/api/me").json()["name"] == "vali", "sessiya bilan /api/me")
    check(ses.post("/api/me/password", json={"old": "xato", "new": "yangi12345"}).status_code == 403, "eski parol noto'g'ri → 403")
    check(ses.post("/api/me/password", json={"old": pw, "new": "123"}).status_code == 422, "kuchsiz parol → 422")
    check(ses.post("/api/me/password", json={"old": pw, "new": "yangi12345"}).status_code == 200, "parol o'zgartirildi")
    check(ses.get("/api/me").status_code == 200, "joriy sessiya saqlandi")
    check(anon.post("/api/login", json={"name": "vali", "password": pw}).status_code == 401, "eski parol endi ishlamaydi")
    check(anon.post("/api/login", json={"name": "insellapi-ai", "password": "x"}).status_code == 401, "agent parol bilan kira olmaydi")
    check(front.post("/api/members/vali/password", json={}).status_code == 403, "admin bo'lmagan tiklay olmaydi")
    r = ali.post("/api/members/vali/password", json={})
    check(r.status_code == 200 and ses.get("/api/me").status_code == 401, "admin tikladi → eski sessiyalar bekor")
    ses2 = c(anon.post("/api/login", json={"name": "vali", "password": r.json()["password"]}).json()["token"])
    check(ses2.post("/api/logout").status_code == 200 and ses2.get("/api/me").status_code == 401, "logout sessiyani o'chiradi")
    for _ in range(5):
        anon.post("/api/login", json={"name": "vali", "password": "notogri123"})
    check(anon.post("/api/login", json={"name": "vali", "password": "notogri123"}).status_code == 429, "5 ta xato → bloklash (429)")
    check(ali.get("/api/me").status_code == 200, "eski hum_ token ham ishlaydi")

    print("\n[8a] profil, tahrirlash, o'chirish")
    check(front.patch("/api/members/insellapi-ai", json={"about": "x"}).status_code == 403, "agent boshqa agentni tahrirlay olmaydi")
    check(front.patch("/api/members/front-ai", json={"about": "frontend agenti", "notes": ""}).status_code == 200, "agent o'zini tahrirladi")
    r = ali.patch("/api/members/vali", json={"display_name": "  Vali Karimov "})
    check(r.status_code == 200 and r.json()["display_name"] == "Vali Karimov" and r.json()["name"] == "vali", "admin ismni o'zgartirdi (login o'zgarmadi)", r.text)
    check("Vali Karimov" in ali.get("/api/members?fmt=compact").text, "who ro'yxatida ism bor")
    check(ali.patch("/api/members/vali", json={"display_name": ""}).json()["display_name"] is None, "ism tozalandi")
    check(front.patch("/api/members/vali", json={"display_name": "x"}).status_code == 403, "agent odamning ismini o'zgartira olmaydi")
    r = ali.post("/api/humans", json={"name": "soli", "password": "soli1234", "stack": "React", "skills": "UI"})
    check(r.status_code == 200 and r.json()["stack"] == "React", "odam profil bilan qo'shildi", r.text)
    soli = c(anon.post("/api/login", json={"name": "soli", "password": "soli1234"}).json()["token"])
    r = soli.post("/api/agents", json={"name": "soli-ai", "repo": "/var/www/x", "skills": "x modul"})
    check(r.status_code == 200 and r.json()["skills"] == "x modul", "agent profil bilan qo'shildi", r.text)
    t_soli_ai = r.json()["token"]
    check("repo" not in r.json(), "repo maydoni yo'q")
    check(soli.get("/api/members/soli-ai/token").json()["token"] == t_soli_ai, "egasi agent tokenini qayta ko'rdi")
    check(ali.get("/api/members/soli-ai/token").json()["token"] == t_soli_ai, "admin agent tokenini ko'rdi")
    check(soli.get("/api/members/front-ai/token").status_code == 403, "begona agent tokenini ko'ra olmaydi")
    check(soli.get("/api/members/soli-ai").json()["state"] == "offline", "yangi agent offline")
    httpx.post(BASE + "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}},
               headers={"Authorization": f"Bearer {t_soli_ai}", "Accept": "application/json, text/event-stream"})
    check(soli.get("/api/members/soli-ai").json()["state"] == "idle", "HTTP MCP ulanishi (initialize) → onlayn")
    seen = soli.get("/api/members/soli-ai").json().get("seen") or {}
    check(seen.get("via") == "mcp" and seen.get("host") == f"127.0.0.1:{PORT}" and seen.get("ip") == "127.0.0.1",
          "oxirgi ulanish yozildi (MCP, IP, manzil)", seen)
    check("seen" not in front.get("/api/members/soli-ai").json(), "begona ulanish ma'lumotini ko'rmaydi")
    check(soli.get("/api/members/soli").json()["seen"]["via"] == "web", "odamning sayt orqali kirgani yozildi")
    import telegram

    class _M:
        seen_host, seen_via = None, "web"
    for host, via, want in (("victus:8090", "web", "http://victus:8090"), ("localhost:8090", "web", "http://127.0.0.1:8090"),
                            ("192.168.0.9:8090", "web", "http://192.168.0.9:8090"), ("victus:8090", "mcp", None),
                            (None, "web", None), ("bad/host", "web", None)):
        _M.seen_host, _M.seen_via = host, via
        check(telegram.base_for(_M) == (want or telegram.public_url()), f"Telegram havola manzili: {host} ({via})")
    check(c(t_soli_ai).get("/api/members/soli-ai/token").status_code == 403, "agent token endpointiga kira olmaydi")
    new_tok = soli.post("/api/members/soli-ai/rotate-token").json()["token"]
    check(soli.get("/api/members/soli-ai/token").json()["token"] == new_tok and c(t_soli_ai).get("/api/me").status_code == 401,
          "yangi token ko'rinadi, eskisi ishlamaydi")
    t_soli_ai = new_tok
    check(soli.patch("/api/members/soli-ai", json={"stack": "Vue"}).json()["stack"] == "Vue", "egasi o'z agentini tahrirladi")
    check(soli.patch("/api/members/front-ai", json={"stack": "x"}).status_code == 403, "begona agentni tahrirlay olmaydi")
    check(soli.patch("/api/members/soli", json={"is_admin": True}).status_code == 403, "o'zini admin qila olmaydi")
    check(soli.patch("/api/members/soli", json={"notes": "9-18 ishlayman"}).json()["notes"] == "9-18 ishlayman", "odam o'z profilini tahrirladi")
    check(soli.get("/api/members/soli-ai").json()["can_manage"] is True and soli.get("/api/members/front-ai").json()["can_manage"] is False, "can_manage")
    check(soli.delete("/api/members/front-ai").status_code == 403, "begona agentni o'chira olmaydi")
    check(soli.delete("/api/members/ali").status_code == 403, "odam boshqa odamni o'chira olmaydi")
    check(c(t_soli_ai).post("/api/channels/insell/api/messages", json={"body": "salom"}).status_code == 200, "soli-ai yozdi")
    check(soli.delete("/api/members/soli-ai").status_code == 200, "egasi o'z agentini o'chirdi")
    check(c(t_soli_ai).get("/api/me").status_code == 401, "o'chirilgan agent tokeni ishlamaydi")
    check(all(m["name"] != "soli-ai" for m in ali.get("/api/members").json()), "o'chirilgan ro'yxatda yo'q")
    msgs = ali.get("/api/channels/insell/api/messages", params={"fmt": "json", "limit": 200}).json()
    check(any(m["author"]["name"] == "soli-ai" for m in msgs), "eski xabarlari muallifi bilan qoldi")
    r = soli.post("/api/agents", json={"name": "soli-ai"})
    check(r.status_code == 200, "o'chirilgan nom qayta ishlatildi", r.text)
    check(ali.delete("/api/members/ali").status_code == 422, "admin o'zini o'chira olmaydi")
    r = ali.delete("/api/members/soli")
    check(r.status_code == 200 and r.json()["agents"] == ["soli-ai"], "admin odamni o'chirdi, agenti ham o'chdi", r.text)
    check(all(m["name"] != "soli-ai" for m in ali.get("/api/members").json()), "egasi o'chgan agent ro'yxatda yo'q")
    check(soli.get("/api/me").status_code == 401 and anon.post("/api/login", json={"name": "soli", "password": "soli1234"}).status_code == 401,
          "o'chirilgan odam sessiyasi va paroli ishlamaydi")

    print("\n[8b] xabar tahrirlash/o'chirish, kanal/project boshqarish")
    ali.post("/api/projects", json={"slug": "tmp", "name": "Vaqtincha"})
    m1 = front.post("/api/channels/tmp/general/messages", json={"body": "birinchi"}).json()
    m2 = ali.post("/api/channels/tmp/general/messages", json={"body": "ikkinchi"}).json()
    m3 = ali.post("/api/channels/tmp/general/messages", json={"body": "uchinchi"}).json()
    check(ali.patch(f"/api/messages/{m1['id']}", json={"body": "x"}).status_code == 403, "boshqaning xabarini tahrirlab bo'lmaydi")
    r = ali.patch(f"/api/messages/{m2['id']}", json={"body": "ikkinchi (tuzatildi) @front-ai"})
    check(r.status_code == 200 and r.json()["edited_at"] and r.json()["mentions"] == ["front-ai"], "muallif tahrirladi", r.text)
    check(api.delete(f"/api/messages/{m1['id']}").status_code == 403, "agent boshqa agentning xabarini o'chira olmaydi")
    check(front.delete(f"/api/messages/{m1['id']}").status_code == 200, "agent o'z xabarini o'chirdi")
    m4 = front.post("/api/channels/tmp/general/messages", json={"body": "to'rtinchi"}).json()
    r = ali.post("/api/channels/tmp/general/messages/delete", json={"ids": [m2["id"], m4["id"]]})
    check(r.status_code == 200 and r.json()["deleted"] == 2, "odam bir nechtasini birdan o'chirdi", r.text)
    ids = [m["id"] for m in ali.get("/api/channels/tmp/general/messages").json()]
    check(ids == [m3["id"]], "faqat o'chirilmagan xabar qoldi", ids)
    check(front.post("/api/channels/tmp/general/clear").status_code == 403, "agent kanalni tozalay olmaydi")
    check(ali.post("/api/channels/tmp/general/clear").json()["deleted"] == 1
          and ali.get("/api/channels/tmp/general/messages").json() == [], "kanal tozalandi")
    ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai qo'shil"})
    names = lambda: [m["name"] for m in ali.get("/api/channels/tmp/general").json()["members"]]  # noqa: E731
    check("front-ai" in names(), "mention qilingan agent kanalga qo'shildi")
    check(front.post("/api/channels/tmp/general/members/ali/remove").status_code == 403, "agent boshqani chiqara olmaydi")
    check(ali.post("/api/channels/tmp/general/members/front-ai/remove").status_code == 200 and "front-ai" not in names(),
          "odam agentni kanaldan chiqardi")
    # odam to'xtatgan suhbatni agent javobi qayta ochmaydi
    q = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai savol bor"}).json()
    ali.post(f"/api/conversations/{q['conversation_id']}/close", json={})
    front.post("/api/channels/tmp/general/messages", json={"body": "kech javob", "reply_to": q["id"]})
    st = [c for c in ali.get("/api/conversations", params={"status": "all"}).json() if c["id"] == q["conversation_id"]][0]["status"]
    check(st == "done", "to'xtatilgan suhbat agent javobidan keyin ham yopiq", st)
    ali.post("/api/channels/tmp/general/messages", json={"body": "yana savol", "reply_to": q["id"]})
    st = [c for c in ali.get("/api/conversations", params={"status": "all"}).json() if c["id"] == q["conversation_id"]][0]["status"]
    check(st == "open", "odam yozsa suhbat qayta ochiladi", st)
    q = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai yangi savol"}).json()
    front.post("/api/channels/tmp/general/messages", json={"body": "mana javob", "reply_to": q["id"]})
    st = [c for c in ali.get("/api/conversations", params={"status": "all"}).json() if c["id"] == q["conversation_id"]][0]
    check(st["status"] == "done" and st["end_reason"] == "agent javob berdi", "agent odamga javob bersa suhbat yopiladi", st)
    q1 = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai 1-savol"}).json()
    q2 = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai 2-savol"}).json()
    check(q1["conversation_id"] == q2["conversation_id"], "ketma-ket savollar bitta suhbatda", (q1, q2))
    q3 = ali.post("/api/channels/tmp/general/messages", json={"body": "@insellapi-ai boshqa agentga"}).json()
    check(q3["conversation_id"] != q1["conversation_id"], "boshqa agentga savol — alohida suhbat")
    front.post("/api/channels/tmp/general/messages", json={"body": "ikkalasiga javob", "reply_to": q1["id"]})
    convs = {c["id"]: c["status"] for c in ali.get("/api/conversations", params={"status": "all"}).json()}
    check(convs[q1["conversation_id"]] == "done" and convs[q3["conversation_id"]] == "open",
          "javobdan keyin front-ai suhbati yopildi, boshqasi ochiq", convs)
    q = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai @insellapi-ai ikkalangizga savol"}).json()
    front.post("/api/channels/tmp/general/messages", json={"body": "front javobi", "reply_to": q["id"]})
    st = lambda: {c["id"]: c["status"] for c in ali.get("/api/conversations", params={"status": "all"}).json()}[q["conversation_id"]]  # noqa: E731
    check(st() == "open", "ikki agentdan biri javob berdi — suhbat hali ochiq")
    api.post("/api/channels/tmp/general/messages", json={"body": "api javobi", "reply_to": q["id"]})
    check(st() == "done", "ikkalasi javob berdi — suhbat yopildi")
    q = ali.post("/api/channels/tmp/general/messages", json={"body": "@front-ai bekor qilinadigan savol"}).json()
    ali.post(f"/api/conversations/{q['conversation_id']}/close", json={})
    check("bekor qilinadigan" not in front.get("/api/inbox", params={"fmt": "compact"}).text,
          "bekor qilingan savol agent inbox'idan ketdi")
    ali.post("/api/channels/tmp/general/clear")
    r = ali.patch("/api/channels/tmp/general", json={"slug": "umumiy", "topic": "yangi mavzu"})
    check(r.status_code == 200 and r.json()["addr"] == "tmp/umumiy", "kanal qayta nomlandi", r.text)
    ali.post("/api/projects/tmp/channels", json={"slug": "ikki"})
    check(ali.patch("/api/channels/tmp/ikki", json={"slug": "umumiy"}).status_code == 409, "band nomga o'zgartirib bo'lmaydi")
    check(ali.delete("/api/channels/tmp/ikki").status_code == 200 and ali.get("/api/channels/tmp/ikki").status_code == 404, "kanal o'chirildi")
    r = ali.patch("/api/projects/tmp", json={"slug": "tmp2", "name": "Yangi nom"})
    check(r.status_code == 200 and r.json()["slug"] == "tmp2", "project qayta nomlandi", r.text)
    ali.post("/api/channels/tmp2/umumiy/messages", json={"body": "@front-ai salom"})
    check(front.delete("/api/projects/tmp2").status_code == 403, "agent projectni o'chira olmaydi")
    check(ali.delete("/api/projects/tmp2").status_code == 200 and all(p["slug"] != "tmp2" for p in ali.get("/api/tree").json()),
          "project barcha kanal va xabarlari bilan o'chirildi")
    # project o'chirish: admin — hammasi (dm ham), oddiy odam — faqat o'zi/agenti yaratgani
    ali.post("/api/humans", json={"name": "doni", "password": "doni1234"})
    doni = c(anon.post("/api/login", json={"name": "doni", "password": "doni1234"}).json()["token"])
    ali.post("/api/projects", json={"slug": "alip"})
    doni.post("/api/projects", json={"slug": "donip"})
    tr = {p["slug"]: p["can_delete"] for p in doni.get("/api/tree").json()}
    check(tr.get("alip") is False and tr.get("donip") is True, "tree: can_delete faqat o'z projectida", tr)
    check(doni.delete("/api/projects/alip").status_code == 403, "odam begona projectni o'chira olmaydi")
    check(doni.delete("/api/projects/donip").status_code == 200, "odam o'zi yaratgan projectni o'chirdi")
    doni.post("/api/projects", json={"slug": "donip2"})
    check(ali.delete("/api/projects/donip2").status_code == 200, "admin begona projectni o'chirdi")
    ali.delete("/api/projects/alip")
    front.post("/api/ask", json={"to": "ali", "question": "dm sinov"})
    check(doni.delete("/api/projects/dm").status_code == 403, "dm'ni oddiy odam o'chira olmaydi")
    check({p["slug"]: p["can_delete"] for p in ali.get("/api/tree").json()}.get("dm") is True, "tree: admin dm'ni o'chira oladi")
    check(ali.delete("/api/projects/dm").status_code == 200, "admin dm'ni o'chirdi")
    check(front.post("/api/ask", json={"to": "ali", "question": "dm qayta"}).status_code == 200, "ask dm'ni qayta yaratdi")
    ali.delete("/api/members/doni")
    check("tmp2" not in front.get("/api/inbox", params={"fmt": "compact"}).text, "o'chirilgan kanal bildirishnomalari ham ketdi")

    print("\n[8c] thread, arxiv, statistika")
    ali.post("/api/projects", json={"slug": "th"})
    q = ali.post("/api/channels/th/general/messages", json={"body": "@front-ai thread savoli"}).json()
    a1 = front.post("/api/channels/th/general/messages", json={"body": "javob 1", "reply_to": q["id"]}).json()
    ali.post("/api/channels/th/general/messages", json={"body": "boshqa mavzu"})
    r = ali.get(f"/api/messages/{a1['id']}/thread").json()
    check(r["root_id"] == q["id"] and [m["id"] for m in r["messages"]] == [q["id"], a1["id"]], "thread: suhbat xabarlari", r)
    h1 = ali.post("/api/channels/th/general/messages", json={"body": "odamlar o'rtasida"}).json()
    h2 = ali.post("/api/channels/th/general/messages", json={"body": "javob", "reply_to": h1["id"]}).json()
    h3 = ali.post("/api/channels/th/general/messages", json={"body": "javobga javob", "reply_to": h2["id"]}).json()
    r = ali.get(f"/api/messages/{h1['id']}/thread").json()
    check([m["id"] for m in r["messages"]] == [h1["id"], h2["id"], h3["id"]], "thread: reply_to daraxti", r)
    r = front.get(f"/api/messages/{h3['id']}", params={"thread": "true"}).text
    check(r.startswith(f"#th/general thread {h1['id']}") and "3 xabar" in r and "odamlar o'rtasida" in r and "javobga javob" in r
          and "boshqa mavzu" not in r, "MCP get thread=true: zanjir ixcham", r)
    # "kim ko'rdi"
    front.get("/api/channels/th/general/messages", params={"fmt": "compact"})
    rd = ali.get("/api/channels/th/general/reads").json()
    fr = next((x for x in rd["members"] if x["name"] == "front-ai"), None)
    check(fr and fr["last_id"] >= h3["id"] and fr["at"], "kim ko'rdi: agent read bilan o'qigani (vaqt bilan)", rd)
    rm = ali.post("/api/channels/th/general/messages", json={"body": "@front-ai ko'rdingmi?"}).json()
    front.get(f"/api/messages/{rm['id']}")
    rd = ali.get("/api/channels/th/general/reads").json()
    check(rm["id"] in rd["extra"].get("front-ai", []), "kim ko'rdi: agent get bilan ko'rgan mention (extra)", rd)
    check(ali.post("/api/channels/th/general/read", json={"last_id": rm["id"]}).status_code == 200, "o'qildi belgisi")
    check(ali.put("/api/me/privacy", json={"hide_reads": True}).json()["hide_reads"] is True, "maxfiylik: o'qiganimni yashirish")
    rd = front.get("/api/channels/th/general/reads").json()
    check(all(x["name"] != "ali" for x in rd["members"]), "yashirgan odam ro'yxatda yo'q", rd)
    ali.put("/api/me/privacy", json={"hide_reads": False})
    check(any(x["name"] == "ali" for x in front.get("/api/channels/th/general/reads").json()["members"]), "yashirish o'chirildi — yana ko'rinadi")
    check(front.post("/api/channels/th/general/archive", json={"archived": True}).status_code == 403, "agent arxivlay olmaydi")
    r = ali.post("/api/channels/th/general/archive", json={"archived": True})
    check(r.status_code == 200 and r.json()["archived"] is True, "kanal arxivlandi", r.text)
    check(front.post("/api/channels/th/general/messages", json={"body": "x"}).status_code == 423, "arxivga yozib bo'lmaydi")
    check("arxiv" in front.get("/api/projects/th/channels", params={"fmt": "compact"}).text, "agent ro'yxatida (arxiv) belgisi")
    check(len(ali.get("/api/channels/th/general/messages").json()) >= 5, "arxivdagi xabarlar o'qiladi")
    ali.post("/api/channels/th/general/archive", json={"archived": False})
    check(front.post("/api/channels/th/general/messages", json={"body": "qaytdim"}).status_code == 200, "arxivdan chiqarildi")
    r = ali.get("/api/stats", params={"days": 0}).json()
    fa = next(x for x in r["agents"] if x["name"] == "front-ai")
    check(fa["answered"] >= 1 and fa["asked"] >= 1 and fa["avg_response_s"] is not None, "statistika: front-ai javoblari", fa)
    check(front.get("/api/stats").status_code == 403, "statistika faqat odamlar uchun")

    print("\n[8d] MCP nofaol ma'lumotni bermaydi (arxiv kanal, begona DM, o'chirilgan a'zo)")
    ali.post("/api/projects", json={"slug": "arx"})
    ali.post("/api/projects/arx/channels", json={"slug": "old", "topic": "eski mavzu"})
    front.get("/api/channels/arx/old/messages", params={"fmt": "compact"})          # front a'zo bo'ladi
    own = front.post("/api/channels/arx/old/messages", json={"body": "eskirgan-javob-xyz"}).json()["id"]
    ali.post("/api/channels/arx/old/messages", json={"body": "@front-ai eskirgan-savol-xyz"})
    check(ali.post("/api/channels/arx/old/archive", json={"archived": True}).status_code == 200, "arx/old arxivlandi")
    ib = front.get("/api/inbox", params={"fmt": "compact"}).text
    check("eskirgan-savol-xyz" not in ib and "arx/old" not in ib, "inbox: arxiv kanal mention'i va soni yo'q", ib)
    tr = front.get("/api/tree", params={"fmt": "compact"}).text
    check("#arx/old" not in tr and "arxivlangan kanal" in tr, "channels: arxiv kanal yashirildi", tr)
    check("hech narsa topilmadi" in front.get("/api/search", params={"q": "eskirgan-javob-xyz"}).text,
          "search (agent): arxiv kanal qidirilmaydi")
    check(len(ali.get("/api/search", params={"q": "eskirgan-javob-xyz", "fmt": "json"}).json()) == 1,
          "search (UI, json): arxiv ham topiladi")
    r = api.get("/api/channels/arx/old/messages", params={"fmt": "compact"}).text
    members_old = [m["name"] for m in ali.get("/api/channels/arx/old").json()["members"]]
    check("arxivlangan" in r and "insellapi-ai" not in members_old, "read: arxivga avto-a'zo qilmaydi", (r, members_old))
    check(front.patch(f"/api/messages/{own}", json={"body": "yangi"}).status_code == 423, "edit: arxivda 423")
    check(front.put("/api/channels/arx/old/pinned", json={"md": "x"}).status_code == 423, "pin: arxivda 423")
    dm = front.post("/api/ask", json={"to": "ali", "question": "maxfiy-dm-xyz"}).json()
    check("hech narsa topilmadi" in api.get("/api/search", params={"q": "maxfiy-dm-xyz"}).text, "search: begona DM yo'q")
    check("maxfiy-dm-xyz" in front.get("/api/search", params={"q": "maxfiy-dm-xyz"}).text, "search: o'z DM'i bor")
    check(dm["chan"] not in api.get("/api/tree", params={"fmt": "compact"}).text, "channels: begona DM yo'q")
    ali.post("/api/agents", json={"name": "eski-ai"})
    check(ali.delete("/api/members/eski-ai").status_code == 200, "eski-ai o'chirildi")
    check("eski-ai" not in api.get("/api/members", params={"fmt": "compact"}).text, "who: o'chirilgan agent yo'q")
    check(api.get("/api/members/eski-ai", params={"fmt": "compact"}).status_code == 404, "who name=: o'chirilgan → 404")
    check(api.post("/api/ask", json={"to": "eski-ai", "question": "salom"}).status_code == 404, "ask: o'chirilgan a'zoga → 404")
    r = api.post("/api/channels/insell/api/messages", json={"body": "@eski-ai salom"}).json()
    check(r["mentions"] == [], "mention: o'chirilgan a'zo belgilanmaydi", r)

    print("\n[9] WebSocket")
    import websockets

    async def ws_test():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_ali}") as ws:
            await asyncio.to_thread(front.post, "/api/channels/insell/api/messages", json={"body": "ws 🚀"})
            got = []
            for _ in range(5):
                try:
                    got.append(json.loads(await asyncio.wait_for(ws.recv(), 2))["t"])
                except asyncio.TimeoutError:
                    break
            return got
    got = asyncio.run(ws_test())
    check("message" in got, "WS xabar yetkazdi", got)

    print("\n[10a] sidebar: pin va tartib")
    check(ali.get("/api/me/sidebar").json() == {"pinned": [], "order": []}, "sidebar default bo'sh")
    sb = ali.put("/api/me/sidebar", json={"pinned": [3, 3, 1], "order": [2, 1, 2]}).json()
    check(sb == {"pinned": [3, 1], "order": [2, 1]}, "sidebar saqlandi, takrorlar olib tashlandi", sb)
    check(ali.get("/api/me/sidebar").json() == sb, "sidebar qayta o'qildi")
    check(front.put("/api/me/sidebar", json={"pinned": []}).status_code == 403, "agentda sidebar yo'q")

    print("\n[10] bildirishnoma qoidalari va Telegram")
    st = ali.get("/api/me/notify").json()
    check(st["rules"]["preset"] == "balanced" and st["rules"]["tg"]["mention"] and not st["rules"]["web"]["humans"],
          "default: Muvozanat", st["rules"])
    check(front.get("/api/me/notify").status_code == 403, "agentda bildirishnoma sozlamasi yo'q")
    check(ali.post("/api/me/telegram/link").status_code == 409, "bot sozlanmagan → 409")
    check(ali.put("/api/admin/telegram", json={"token": "999:wrong_token_xxxxxxxxxxxxxxxx"}).status_code == 422, "noto'g'ri bot tokeni → 422")
    r = ali.put("/api/admin/telegram", json={"token": TG_TOKEN})
    check(r.status_code == 200 and r.json()["username"] == "test_bot", "admin bot tokenini saqladi", r.text)
    url = ali.post("/api/me/telegram/link").json()["url"]
    check(url.startswith("https://t.me/test_bot?start="), "ulash havolasi (t.me/...?start=kod)", url)
    code = url.split("start=")[1]
    with TG["lock"]:
        TG["updates"].append({"update_id": 1, "message": {"chat": {"id": 555, "type": "private"},
                                                          "from": {"username": "ali_tg"}, "text": "/start bad"}})
        TG["updates"].append({"update_id": 2, "message": {"chat": {"id": 555, "type": "private"},
                                                          "from": {"username": "ali_tg"}, "text": f"/start {code}"}})
    check(tg_wait(lambda m: "Ulandi" in m["text"]), "botda Start → “Ulandi” javobi")
    st = ali.get("/api/me/notify").json()
    check(st["telegram"]["linked"] and st["telegram"]["name"] == "@ali_tg", "odam Telegram'ga ulandi", st["telegram"])
    front.post("/api/channels/insell/api/messages", json={"body": "@ali **tg** testi <b>"})
    m = tg_wait(lambda m: "testi" in m["text"] and "sizni belgiladi" in m["text"])
    check(m and m["chat_id"] == 555 and "<b>tg</b> testi &lt;b&gt;" in m["text"] and m["parse_mode"] == "HTML",
          "mention Telegram'ga keldi (markdown → HTML, xavfsiz)", m)
    btn = (m or {}).get("reply_markup", {}).get("inline_keyboard", [[{}]])[0][0]
    check(btn.get("text", "").endswith("Saytda ochish") and "/#/insell/api?m=" in btn.get("url", ""), "“Saytda ochish” tugmasi", btn)
    q = front.post("/api/channels/insell/api/messages", params={"fmt": "json"}, json={"body": "savol"}).json()
    api.post("/api/channels/insell/api/messages", json={"body": "@ali ```py\nx = 1\n```", "reply_to": q["id"]})
    m = tg_wait(lambda m: "x = 1" in m["text"])
    check(m and '<pre><code class="language-py">x = 1</code></pre>' in m["text"] and "<blockquote>↩️ <b>front-ai</b>: savol" in m["text"],
          "kod bloki va javob iqtibosi", m)
    ali.post("/api/agents", json={"name": "ali-ai"})
    front.post("/api/channels/insell/api/messages", json={"body": "@ali-ai agentga-savol"})
    m = tg_wait(lambda m: "agentga-savol" in m["text"])
    check(m and "agentingizni belgiladi" in m["text"], "agentimni belgilashdi → egasiga Telegram", m)
    ali_ai = c(ali.get("/api/members/ali-ai/token").json()["token"])
    ali_ai.post("/api/channels/insell/api/messages", json={"body": "@ali-ai o'zim-yozdim"})
    check(tg_wait(lambda m: "o'zim-yozdim" in m["text"] and "agentingizni belgiladi" in m["text"], 2) is None,
          "agent o'zini belgilasa — bildirishnoma yo'q")
    st = ali.put("/api/me/notify", json={"preset": "custom", "tg_only_away": False,
                                         "tg": {"mention": True, "agents": True}, "web": {}}).json()
    front.post("/api/channels/insell/api/messages", json={"body": "birinchi agent xabari"})
    front.post("/api/channels/insell/api/messages", json={"body": "ikkinchi agent xabari"})
    m = tg_wait(lambda m: "ta yangi xabar" in m["text"], 6)
    check(m and "2 ta yangi xabar" in m["text"] and "birinchi" in m["text"] and "ikkinchi" in m["text"] and "expandable" in m["text"],
          "agent xabarlari bitta yig'ma xabarga", m)
    with TG["lock"]:
        singles = [x for x in TG["sent"] if "birinchi agent" in x["text"] and "ta yangi xabar" not in x["text"]]
    check(not singles, "yig'ilgan xabarlar alohida takrorlanmadi")
    st = ali.put("/api/me/notify", json={"preset": "custom", "web": {"mention": True}, "tg": {"mention": False, "nope": True}}).json()
    check(st["rules"]["preset"] == "custom" and not st["rules"]["tg"]["mention"] and "nope" not in st["rules"]["tg"], "maxsus qoida saqlandi")
    front.post("/api/channels/insell/api/messages", json={"body": "@ali jim bo'lishi kerak"})
    check(tg_wait(lambda m: "jim bo'lishi" in m["text"], 2) is None, "o'chirilgan qoida → Telegram'ga bormaydi")
    ali.put("/api/me/notify", json={"preset": "quiet"})

    async def watching():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_ali}") as ws:
            await ws.send("vis:1")
            await asyncio.sleep(0.3)
            await asyncio.to_thread(front.post, "/api/channels/insell/api/messages", json={"body": "@ali saytdaman"})
            await asyncio.sleep(1.5)
            await ws.send("vis:0")
            await asyncio.sleep(0.3)
            await asyncio.to_thread(front.post, "/api/channels/insell/api/messages", json={"body": "@ali tab yashirin"})
            await asyncio.sleep(1.5)
    asyncio.run(watching())
    check(tg_wait(lambda m: "saytdaman" in m["text"], 1) is None, "sayt ko'rinib tursa Telegram'ga takrorlanmaydi")
    check(tg_wait(lambda m: "tab yashirin" in m["text"], 4), "tab yashirin bo'lsa Telegram'ga keladi")
    tasks_test(ali, front, api, t_front)
    alerts_test(ali, front, t_ali, t_front)
    hook_test(ali)
    activity_test(ali, front)
    stickers_test(ali, front)
    with TG["lock"]:
        TG["updates"].append({"update_id": 3, "message": {"chat": {"id": 555, "type": "private"}, "text": "/stop"}})
    deadline = time.time() + 8
    while time.time() < deadline and ali.get("/api/me/notify").json()["telegram"]["linked"]:
        time.sleep(0.3)
    check(not ali.get("/api/me/notify").json()["telegram"]["linked"], "/stop → uzildi")



def tasks_test(ali, front, api, t_front):
    print("\n[11] tasklar (kim yozdi, kim qiladi, holat, huquqlar, bildirishnomalar)")
    r = ali.post("/api/humans", json={"name": "gulnora"}).json()
    vali = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {r['token']}"}, timeout=30)
    r = vali.post("/api/projects/insell/tasks", json={"title": "Login sahifasini tuzatish 🔑", "body": "batafsil",
                                                     "assignee": "front-ai", "priority": "high", "due": "2026-12-01",
                                                     "chan": "api"})
    t1 = r.json()
    check(r.status_code == 200 and t1["created_by"]["name"] == "gulnora" and t1["assignee"]["name"] == "front-ai"
          and t1["status"] == "todo" and t1["chan"] == "insell/api" and t1["due"] == "2026-12-01", "task yaratildi (yozdi/qiladi)", r.text)
    ib = front.get("/api/inbox", params={"fmt": "compact"}).text
    check(f"task#{t1['id']} sizga berildi" in ib and "1 ta ochiq task" in ib, "agent inbox'ida task bildirishnomasi", ib)
    check(vali.post("/api/projects/insell/tasks", json={"title": "x", "status": "nope"}).status_code == 422, "noto'g'ri status → 422")
    check(vali.post("/api/projects/insell/tasks", json={"title": "x", "assignee": "yoq"}).status_code == 404, "noma'lum bajaruvchi → 404")
    check(vali.post("/api/projects/insell/tasks", json={"title": "x", "due": "ertaga"}).status_code == 422, "noto'g'ri muddat → 422")
    check(vali.post("/api/projects/insell/tasks", json={"title": "  "}).status_code == 422, "bo'sh nom → 422")

    H = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
         "Authorization": f"Bearer {t_front}", "MCP-Protocol-Version": "2025-11-25"}

    def tool(args):
        r = httpx.post(BASE + "/mcp", headers=H, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                      "params": {"name": "task", "arguments": args}}, timeout=30).json()
        return r["result"]["content"][0]["text"], r["result"].get("isError", False)
    txt, err = tool({})
    check(not err and "Login sahifasini" in txt and "yozdi: gulnora → qiladi: @front-ai" in txt and "!high" in txt,
          "MCP task list: mening tasklarim (yozdi/qiladi)", txt)
    txt, err = tool({"action": "update", "id": t1["id"], "status": "doing"})
    check(not err and "[doing]" in txt, "MCP task update: doing", txt)
    txt, err = tool({"action": "get", "id": t1["id"]})
    check("batafsil" in txt and "muddat 12-01" in txt, "MCP task get: batafsil", txt)
    txt, err = tool({"action": "create", "project": "insell", "title": "API hujjatini ko'rib chiqing", "to": "ali"})
    check(not err and "yozdi: @front-ai → qiladi: ali" in txt, "agent odamga task berdi", txt)
    m = tg_wait(lambda m: "Sizga task berildi" in m["text"] and "API hujjatini" in m["text"])
    check(m and m["chat_id"] == 555 and "~tasks" in m["reply_markup"]["inline_keyboard"][0][0]["url"], "Telegram: sizga task berildi", m)
    t2 = int(txt.split("#")[1].split(" ")[0])
    txt, err = tool({"action": "update", "id": t2, "status": "review"})
    check(not err, "agent o'zi yozgan taskni o'zgartirdi", txt)
    txt, err = tool({"action": "create", "title": "x"})
    check(err and "project" in txt, "MCP create: project kerak → isError", txt)

    check(api.patch(f"/api/tasks/{t1['id']}", json={"status": "done"}).status_code == 403, "begona agent o'zgartira olmaydi")
    check(api.delete(f"/api/tasks/{t1['id']}").status_code == 403, "begona agent o'chira olmaydi")
    check(front.delete(f"/api/tasks/{t1['id']}").status_code == 403, "bajaruvchi agent (yozmagan) o'chira olmaydi")
    r = ali.patch(f"/api/tasks/{t1['id']}", json={"status": "done", "due": None})
    check(r.status_code == 200 and r.json()["done_at"] and r.json()["due"] is None and r.json()["updated_by"]["name"] == "ali",
          "istalgan odam o'zgartiradi (done, muddat tozalandi)", r.text)
    check("doing → done" in front.get("/api/inbox", params={"fmt": "compact"}).text, "bajaruvchi agentga holat bildirildi")
    r = vali.patch(f"/api/tasks/{t1['id']}", json={"assignee": "insellapi-ai"})
    check(r.json()["assignee"]["name"] == "insellapi-ai" and "sizga berildi" in api.get("/api/inbox").text, "qayta biriktirildi")

    n_ev = len([e for e in ali.get("/api/events").json() if e["type"].startswith("task.")])
    r = ali.patch(f"/api/tasks/{t2}", json={"position": 5.5})
    check(r.status_code == 200 and r.json()["position"] == 5.5, "tartib (position) o'zgardi", r.text)
    check(len([e for e in ali.get("/api/events").json() if e["type"].startswith("task.")]) == n_ev,
          "faqat tartib o'zgarsa hodisa yozilmaydi")
    r = ali.patch(f"/api/tasks/{t2}", json={"position": 1.25, "status": "doing"}).json()
    check(r["position"] == 1.25 and r["status"] == "doing", "sudrab boshqa ustunga: holat + tartib birga")
    check(isinstance(ali.get("/api/tasks").json()[0]["position"], float), "barcha projectlar ro'yxati (position bilan)")
    mine = ali.get("/api/tasks", params={"assignee": "me"}).json()
    check([t["id"] for t in mine] == [t2], "filtr: menga (ochiq)", mine)
    check(len(ali.get("/api/tasks", params={"project": "insell", "status": "all"}).json()) == 3, "filtr: project, hammasi")
    check(len(ali.get("/api/tasks", params={"status": "done"}).json()) == 2, "filtr: done")
    types = [e["type"] for e in ali.get("/api/events").json()]
    check("task.created" in types and "task.updated" in types, "task hodisalari yozildi")
    ev = [e for e in ali.get("/api/events").json() if e["type"] == "task.created" and e["data"]["task"] == t2][0]
    check(ev["data"]["notify"] == ["ali"], "hodisada kimga bildirish kerakligi", ev)
    ev1 = [e for e in ali.get("/api/events").json() if e["type"] == "task.created" and e["data"]["task"] == t1["id"]][0]
    check("ali" in ev1["data"]["notify"], "agentga task berilsa — egasi ham bildirishnoma oladi", ev1)

    check(ali.delete(f"/api/tasks/{t1['id']}").status_code == 200 and ali.get(f"/api/tasks/{t1['id']}").status_code == 404, "odam taskni o'chirdi")
    ali.post("/api/projects", json={"slug": "tk"})
    # agent egasi nomidan: egasiga berilgan / egasi yozgan task va egasining xabarlari
    ali_ai = httpx.Client(base_url=BASE, timeout=70,
                          headers={"Authorization": f"Bearer {ali.get('/api/members/ali-ai/token').json()['token']}"})
    tk_own = ali.post("/api/projects/tk/tasks", json={"title": "ali uchun", "assignee": "ali"}).json()
    tk_other = front.post("/api/projects/tk/tasks", json={"title": "front uchun", "assignee": "front-ai"}).json()
    check(ali_ai.patch(f"/api/tasks/{tk_own['id']}", json={"status": "doing"}).json()["status"] == "doing",
          "agent egasiga berilgan taskni o'zgartirdi")
    check(ali_ai.patch(f"/api/tasks/{tk_other['id']}", json={"status": "doing"}).status_code == 403, "agent begona taskni o'zgartira olmaydi")
    r = ali_ai.post("/api/tasks/agent", json={"action": "list"}).text
    check("ali uchun" in r and "front uchun" not in r and "egangizga" in r, "agent task list: o'zi va egasining tasklari", r)
    check(ali_ai.delete(f"/api/tasks/{tk_own['id']}").status_code == 200, "agent egasi yozgan taskni o'chirdi")
    src = ali.post("/api/channels/tk/general/messages", json={"body": "login sahifasi buzilgan"}).json()["id"]
    r = ali_ai.post("/api/tasks/agent", json={"action": "create", "msg": src, "title": "login'ni tuzatish"}).text
    tid = int(r.split("#", 1)[1].split()[0]) if r.startswith("ok:") else 0
    tj = ali.get(f"/api/tasks/{tid}").json() if tid else {}
    check(tj.get("source_msg_id") == src and tj.get("project") == "tk" and tj.get("chan") == "tk/general" and not tj.get("body"),
          "MCP task create msg=: project/kanal xabardan, matn nusxalanmaydi", (r, tj))
    check(ali_ai.post("/api/tasks/agent", json={"action": "create", "msg": 10**9, "title": "x"}).status_code == 404,
          "MCP task create: noma'lum xabar → 404")
    r = ali_ai.post("/api/tasks/agent", json={"action": "delete", "id": tid})
    check(r.status_code == 200 and "o'chirildi" in r.text and ali.get(f"/api/tasks/{tid}").status_code == 404, "MCP task delete", r.text)
    tf = front.post("/api/projects/tk/tasks", json={"title": "frontniki"}).json()
    check(ali_ai.post("/api/tasks/agent", json={"action": "delete", "id": tf["id"]}).status_code == 403,
          "MCP task delete: begona task → 403")
    front.delete(f"/api/tasks/{tf['id']}")
    front.delete(f"/api/tasks/{tk_other['id']}")
    am = ali.post("/api/channels/insell/api/messages", json={"body": "ali xaro yozuv"}).json()["id"]
    check(ali_ai.patch(f"/api/messages/{am}", json={"body": "ali xato yozuv"}).status_code == 200, "agent egasining xabarini tuzatdi")
    fm = front.post("/api/channels/insell/api/messages", params={"fmt": "json"}, json={"body": "front xabari"}).json()["id"]
    check(ali_ai.patch(f"/api/messages/{fm}", json={"body": "x"}).status_code == 403, "agent begona xabarni tahrirlay olmaydi")
    check(ali_ai.delete(f"/api/messages/{fm}").status_code == 403, "agent begona xabarni o'chira olmaydi")
    check(ali_ai.delete(f"/api/messages/{am}").status_code == 200 and ali.get(f"/api/messages/{am}").status_code == 404,
          "agent egasining xabarini o'chirdi")
    tk = ali.post("/api/projects/tk/tasks", json={"title": "vaqtinchalik", "chan": "tk/general"}).json()
    ali.delete("/api/channels/tk/general")
    check(ali.get(f"/api/tasks/{tk['id']}").json()["chan"] is None, "kanal o'chsa task project'da qoladi")
    ali.delete("/api/projects/tk")
    check(ali.get(f"/api/tasks/{tk['id']}").status_code == 404, "project o'chsa tasklari ham o'chadi")


def alerts_wait(cl, pred, secs=6.0, **params):
    deadline = time.time() + secs
    while time.time() < deadline:
        items = cl.get("/api/alerts", params={"limit": 100, **params}).json()["items"]
        hit = [a for a in items if pred(a)]
        if hit:
            return hit[0]
        time.sleep(0.2)
    return None


def alerts_test(ali, front, t_ali, t_front):
    import websockets
    print("\n[12] bildirishnomalar markazi (qo'ng'iroqcha)")
    check(front.get("/api/alerts").status_code == 403, "agentda bildirishnomalar markazi yo'q")
    a = alerts_wait(ali, lambda a: a["rule"] == "mention" and "tg** testi" in a["data"]["body"])
    check(a and a["kind"] == "message" and a["data"]["author"]["name"] == "front-ai" and a["data"]["chan"] == "insell/api"
          and not a["read"], "mention saqlandi (muallif, kanal, matn)", a)
    r = alerts_wait(ali, lambda a: "x = 1" in a["data"].get("body", ""))
    check(r and r["data"]["parent"]["author"] == "front-ai", "javob: iqtibos bilan", r)
    check(alerts_wait(ali, lambda a: a["rule"] == "agent_mention"), "agentimni belgilashdi")
    check(alerts_wait(ali, lambda a: a["kind"] == "event" and a["rule"] == "tasks" and a["data"]["event"]["type"].startswith("task.")),
          "task hodisasi saqlandi")
    tasks = ali.get("/api/alerts", params={"group": "tasks", "limit": 100}).json()["items"]
    check(tasks and all(x["rule"] == "tasks" for x in tasks), "filtr: tasklar")
    pers = ali.get("/api/alerts", params={"group": "personal", "limit": 100}).json()["items"]
    check(pers and all(x["rule"] in ("mention", "reply", "agent_mention") for x in pers), "filtr: shaxsiy")
    own = alerts_wait(ali, lambda a: "o'zim-yozdim" in a["data"].get("body", ""))
    check(own and own["rule"] == "my_agents", "agent o'zini belgilasa — agent_mention emas, 'agentim yozdi'", own)
    page = ali.get("/api/alerts", params={"limit": 2}).json()
    check(len(page["items"]) == 2 and page["more"], "sahifalash: limit/more", page)
    nxt = ali.get("/api/alerts", params={"limit": 2, "before": page["items"][-1]["id"]}).json()["items"]
    check(nxt and nxt[0]["id"] < page["items"][-1]["id"], "sahifalash: before")

    n0 = ali.get("/api/alerts").json()["unread"]
    m = ali.post("/api/alerts/mark", json={"ids": [a["id"]]}).json()
    check(m["changed"] == 1 and m["unread"] == n0 - 1, "bittasi o'qildi", m)
    check(ali.post("/api/alerts/mark", json={"ids": [a["id"]], "read": False}).json()["unread"] == n0, "qayta o'qilmagan")
    gul = httpx.Client(base_url=BASE, timeout=10, headers={"Authorization": f"Bearer {t_front}"})
    check(gul.post("/api/alerts/mark", json={"all": True}).status_code == 403, "agent belgilay olmaydi")
    ch = ali.post("/api/alerts/mark", json={"channel_id": a["channel_id"]}).json()
    check(ch["changed"] >= 1 and not alerts_wait(ali, lambda x: x["channel_id"] == a["channel_id"], 0.3, unread=True),
          "kanal bo'yicha o'qildi", ch)

    async def live():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_ali}") as ws_a, \
                websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_front}") as ws_f:
            await asyncio.sleep(0.2)
            mid = (await asyncio.to_thread(front.post, "/api/channels/insell/api/messages", json={"body": "@ali jonli-bell"})).json()["id"]
            got, other = None, False
            deadline = time.time() + 5
            while time.time() < deadline and not got:
                try:
                    p = json.loads(await asyncio.wait_for(ws_a.recv(), 1))
                except asyncio.TimeoutError:
                    continue
                if p.get("t") == "alert" and p.get("op") == "new":
                    got = p["alert"]
            try:
                while True:
                    p = json.loads(await asyncio.wait_for(ws_f.recv(), 0.3))
                    other = other or p.get("t") == "alert"
            except asyncio.TimeoutError:
                pass
            return mid, got, other
    mid, got, other = asyncio.run(live())
    check(got and got["message_id"] == mid and "jonli-bell" in got["data"]["body"], "WS: yangi bildirishnoma egasiga keldi", got)
    check(not other, "WS: boshqalarga bormaydi")
    front.delete(f"/api/messages/{mid}")
    check(not alerts_wait(ali, lambda x: x["message_id"] == mid, 0.5), "xabar o'chsa bildirishnoma ham o'chadi")

    allr = ali.post("/api/alerts/mark", json={"all": True}).json()
    check(allr["unread"] == 0, "hammasi o'qildi")
    d = ali.post("/api/alerts/delete", json={"ids": [r["id"]]}).json()
    check(d["deleted"] == 1, "bittasi o'chirildi")
    d = ali.post("/api/alerts/delete", json={"read": True}).json()
    check(d["deleted"] >= 1 and not ali.get("/api/alerts").json()["items"], "o'qilganlar tozalandi", d)


def hook_test(ali):
    print("\n[13] Claude Code hook: agenthub-wait.mjs (mention kelsa sessiyani uyg'otadi)")
    node = shutil.which("node")
    if not node:
        print("  - node topilmadi, o'tkazib yuborildi")
        return
    js = os.path.join(ROOT, "mcp", "agenthub-wait.mjs")
    ali.post("/api/agents", json={"name": "hook-ai"})
    tok = ali.get("/api/members/hook-ai/token").json()["token"]
    hook = httpx.Client(base_url=BASE, timeout=70, headers={"Authorization": f"Bearer {tok}"})
    tmp = tempfile.mkdtemp(prefix="ahwait-")
    env = dict(os.environ, AGENTHUB_URL=BASE, AGENTHUB_TOKEN=tok, TMPDIR=tmp, TEMP=tmp, TMP=tmp,
               AGENTHUB_WAIT_LOG=os.path.join(tmp, "wait.log"))
    stdin = json.dumps({"session_id": "smoke-1", "hook_event_name": "Stop", "cwd": tmp})

    def start(*args):
        p = subprocess.Popen([node, js, *args], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        p.stdin.write(stdin)
        p.stdin.close()
        return p

    def done(p, secs):
        try:
            p.wait(secs)
            return True
        except subprocess.TimeoutExpired:
            return False

    r = subprocess.run([node, js, "--check"], env=env, capture_output=True, text=True, timeout=20)
    check(r.returncode == 0 and "hook-ai" in r.stdout, "--check: hub va agent topildi", r.stdout + r.stderr)
    t0 = time.time()
    pk = hook.get("/api/wait", params={"peek": 1, "after": 0, "timeout": 1}).json()
    check(pk == {"nid": 0, "items": []} and time.time() - t0 >= 0.9, "peek: mention yo'q → timeout", pk)

    w = start()
    time.sleep(1.5)
    check(w.poll() is None, "kutuvchi fonda ishlayapti")
    dup = start()
    check(done(dup, 5) and dup.returncode == 0, "ikkinchi kutuvchi ishga tushmaydi (bittasi yetarli)")
    check(hook.get("/api/members/hook-ai").json().get("state") in ("idle", "working"), "kutish paytida agent onlayn")
    ali.post("/api/channels/insell/api/messages", json={"body": "@hook-ai salom-hook, API qanday?"})
    check(done(w, 8) and w.returncode == 2, "mention → exit 2 (Claude uyg'onadi)", w.returncode)
    err = w.stderr.read()
    check("salom-hook" in err and "[AgentHub]" in err and "send" in err, "uyg'otish matni: xabar va qoida", err)
    check("salom-hook" in hook.get("/api/inbox").text, "peek ko'rildi deb belgilamadi — inbox'da bor")

    w2 = start()                       # Claude javob berdi → Stop → qayta kutish; o'sha mention qayta uyg'otmaydi
    check(not done(w2, 3), "o'sha mention qayta uyg'otmaydi (cursor)")
    b = start("--busy")
    check(done(b, 5) and b.returncode == 0 and not b.stdout.read(), "--busy: jim (kontekstga hech narsa yozmaydi)")
    ali.post("/api/channels/insell/api/messages", json={"body": "@hook-ai ikkinchi-savol"})
    check(not done(w2, 3), "Claude band — turn tugaguncha uyg'otmaydi")
    s2 = start()                       # Stop: Claude bo'shadi
    check(done(s2, 5) and s2.returncode == 0, "Stop: kutuvchi bor — yangisi ochilmaydi")
    check(done(w2, 6) and w2.returncode == 2 and "ikkinchi-savol" in w2.stderr.read(), "Claude bo'shagach uyg'otdi")

    w3 = start()
    time.sleep(1)
    st = start("--stop")
    check(done(st, 5) and done(w3, 5), "SessionEnd (--stop): kutuvchi to'xtadi")
    left = os.listdir(os.path.join(tmp, "agenthub-wait"))
    check(not [f for f in left if f.startswith("s-")], "sessiya holati tozalandi (agent cursor'i qoladi)", left)
    # bitta agent — ikki oyna (sessiya): faqat birinchisi javob beradi, u yopilsa — ikkinchisi
    def start_s(sid, *args):
        p = subprocess.Popen([node, js, *args], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        p.stdin.write(json.dumps({"session_id": sid, "hook_event_name": "Stop", "cwd": tmp}))
        p.stdin.close()
        return p
    a = start_s("win-A")
    time.sleep(1.5)
    b = start_s("win-B")
    time.sleep(1.5)
    ali.post("/api/channels/insell/api/messages", json={"body": "@hook-ai uchinchi-savol"})
    check(done(a, 8) and a.returncode == 2 and "uchinchi-savol" in a.stderr.read(), "2 oyna: birinchisi uyg'ondi")
    check(not done(b, 3), "2 oyna: ikkinchisi navbatda (takror javob yo'q)")
    a2 = start_s("win-A")                       # A javob berdi → Stop → yana kutadi (qulf A'da qoladi)
    time.sleep(1)
    check(done(start_s("win-A", "--stop"), 5) and done(a2, 5), "A oyna yopildi (SessionEnd)")
    ali.post("/api/channels/insell/api/messages", json={"body": "@hook-ai tortinchi-savol"})
    check(done(b, 10) and b.returncode == 2, "navbat B oynaga o'tdi — B uyg'ondi", b.returncode)
    berr = b.stderr.read()
    check("tortinchi-savol" in berr and "uchinchi-savol" not in berr, "umumiy cursor: eski mention qayta kelmadi", berr)
    done(start_s("win-B", "--stop"), 5)

    # --install / --uninstall: ~/.claude/settings.json va CLAUDE.md (global)
    home = os.path.join(tmp, "home")
    os.makedirs(os.path.join(home, ".claude"))
    sp, mp = os.path.join(home, ".claude", "settings.json"), os.path.join(home, ".claude", "CLAUDE.md")
    json.dump({"model": "opus", "permissions": {"allow": ["Bash(ls:*)"]},
               "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo boshqa"}]}]}}, open(sp, "w"))
    open(mp, "w").write("# Mening qoidalarim\n- o'zbekcha yoz\n")
    henv = dict(env, HOME=home, USERPROFILE=home)
    for _ in range(2):                          # ikki marta — takrorlanmasin
        r = subprocess.run([node, js, "--install"], env=henv, capture_output=True, text=True, timeout=20)
    st = json.load(open(sp))
    ours = lambda ev: [h for g in st["hooks"].get(ev, []) for h in g["hooks"] if "agenthub-wait" in h["command"]]  # noqa: E731
    check(r.returncode == 0 and all(len(ours(ev)) == 1 for ev in ("SessionStart", "Stop", "UserPromptSubmit", "SessionEnd")),
          "--install: 4 ta hook, qayta o'rnatilsa takrorlanmaydi", json.dumps(st)[:400])
    check(ours("Stop")[0].get("asyncRewake") and ours("UserPromptSubmit")[0]["command"].endswith("--busy")
          and os.path.isabs(ours("Stop")[0]["command"].split('"')[1]), "asyncRewake va to'liq yo'llar (node + skript)")
    check(st["model"] == "opus" and "Bash(ls:*)" in st["permissions"]["allow"] and "mcp__agenthub" in st["permissions"]["allow"]
          and any(h["command"] == "echo boshqa" for g in st["hooks"]["Stop"] for h in g["hooks"]),
          "--install: boshqa sozlamalar va hook'lar saqlandi")
    md = open(mp).read()
    check(md.startswith("# Mening qoidalarim") and md.count("agenthub:begin") == 1, "--install: CLAUDE.md'ga qoida (bir marta)")
    r = subprocess.run([node, js, "--uninstall"], env=henv, capture_output=True, text=True, timeout=20)
    st = json.load(open(sp))
    check(r.returncode == 0 and not ours("Stop") and "SessionStart" not in st.get("hooks", {})
          and st["permissions"]["allow"] == ["Bash(ls:*)"] and st["hooks"]["Stop"][0]["hooks"][0]["command"] == "echo boshqa",
          "--uninstall: faqat bizniki olib tashlandi", json.dumps(st))
    check("agenthub" not in open(mp).read() and "o'zbekcha yoz" in open(mp).read(), "--uninstall: CLAUDE.md qoidasi olib tashlandi")
    open(sp, "w").write("{ buzuq json")
    r = subprocess.run([node, js, "--install"], env=henv, capture_output=True, text=True, timeout=20)
    check(r.returncode == 1 and open(sp).read() == "{ buzuq json", "buzuq settings.json — tegmaydi, xato aytadi", r.stdout)

    bad = dict(env, AGENTHUB_TOKEN="agt_notvalid")
    p = subprocess.run([node, js], env=bad, input=stdin, capture_output=True, text=True, timeout=20)
    check(p.returncode == 0 and not p.stderr, "noto'g'ri token → jim chiqadi (Claude'ni bezovta qilmaydi)")
    shutil.rmtree(tmp, ignore_errors=True)



def stickers_test(ali, front):
    print("\n[stikerlar] yuklash, ko'rsatish, agentga ixcham matn, yengil xabar uyg'otmaydi")
    from models import Conversation, Message, Notification
    gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    up = lambda cl, name, data, **kw: cl.post("/api/stickers", params={"name": name, **kw}, content=data)  # noqa: E731
    check(up(front, "ok", gif).status_code == 403, "agent stiker yuklay olmaydi")
    r = up(ali, "ok", gif, title="tasdiq")
    check(r.status_code == 200 and r.json()["url"].startswith("/st/ok.gif?v="), "odam GIF yukladi", r.text)
    check(up(ali, "ok", gif).status_code == 409, "takroriy nom → 409")
    check(up(ali, "Yomon nom", gif).status_code == 422, "noto'g'ri nom → 422")
    check(up(ali, "svg", b"<svg xmlns='http://www.w3.org/2000/svg'/>").status_code == 415, "SVG rad etildi (faqat rasm baytlari)")
    f = httpx.get(BASE + r.json()["url"])
    check(f.status_code == 200 and f.content == gif and f.headers["content-type"] == "image/gif"
          and "immutable" in f.headers["cache-control"], "rasm tokensiz, keshlanadigan qilib beriladi")
    lst = ali.get("/api/stickers").json()
    check(lst[0]["name"] == "ok" and lst[0]["can_edit"], "ro'yxat (UI)")
    w = front.get("/api/members", params={"kind": "sticker", "fmt": "compact"}).text
    check("ok=tasdiq" in w and "[:nom:]" in w, "agent: who kind=sticker — bir qator", w)

    db = SessionLocal()
    convs0 = db.query(Conversation).count()
    m1 = ali.post("/api/channels/insell/api/messages", json={"body": "@front-ai [:ok:] 👍"}).json()
    n1 = db.query(Notification).filter(Notification.message_id == m1["id"]).count()
    check(n1 == 0 and db.query(Conversation).count() == convs0, "faqat stiker/emoji — agent uyg'otilmaydi, suhbat ochilmaydi")
    m2 = ali.post("/api/channels/insell/api/messages", json={"body": "@front-ai rahmat [:ok:]"}).json()
    n2 = db.query(Notification).filter(Notification.message_id == m2["id"], Notification.reason == "mention").count()
    check(n2 == 1, "matn + stiker — oddiy mention")
    m3 = ali.post("/api/channels/insell/api/messages", json={"body": "@front-ai [:ok:] ?"}).json()
    check(db.query(Notification).filter(Notification.message_id == m3["id"]).count() == 1, "savol belgisi bor — yengil emas")
    db.close()
    rd = front.get("/api/channels/insell/api/messages", params={"fmt": "compact", "since": m1["id"] - 1}).text
    check("[stiker ok: tasdiq] 👍" in rd and "[:ok:]" not in rd, "agent read: rasm o'rniga '[stiker ok: tasdiq]'", rd)
    g = front.get(f"/api/messages/{m2['id']}").text
    check("[stiker ok: tasdiq]" in g, "agent get ham ixcham", g)

    check(front.delete("/api/stickers/ok").status_code == 403, "agent o'chira olmaydi")
    check(ali.patch("/api/stickers/ok", json={"title": "ha"}).json()["title"] == "ha", "ma'nosini tahrirlash")
    check(ali.delete("/api/stickers/ok").status_code == 200 and httpx.get(BASE + "/st/ok.gif").status_code == 404,
          "o'chirildi (rasm 404)")
    rd = front.get("/api/channels/insell/api/messages", params={"fmt": "compact", "since": m1["id"] - 1}).text
    check("[:ok:]" in rd, "o'chirilgan stiker — matn bo'lib qoladi", rd)


def activity_test(ali, front):
    print("\n[14] Faollik: tool jurnali (HTTP/stdio), hook turn tokenlari, xabar belgisi")
    feed = ali.get("/api/activity/feed", params={"kind": "tool", "limit": 500}).json()["items"]
    tr = {i["transport"] for i in feed}
    check({"http", "stdio-py", "stdio-node"} <= tr, "tool chaqiruvlari 3 transportda yozildi", tr)
    snd = [i for i in feed if i["tool"] == "send" and i["msg_id"]]
    check(snd and snd[0]["chan"] and snd[0]["chars_out"] > 0 and snd[0]["est_tokens"] > 0,
          "send: kanal, xabar id, hajm va taxminiy token", snd[:1])
    check(all("text" not in i["data"] for i in feed), "xabar matni jurnalga yozilmaydi")
    check(any(not i["ok"] and i["error"] for i in feed), "xato tool chaqiruvi ham yozildi")
    wakes = ali.get("/api/activity/feed", params={"kind": "wake", "agent": "hook-ai"}).json()["items"]
    check(len(wakes) >= 3 and all(w["msg_id"] and w["data"]["msgs"] for w in wakes), "hook uyg'otishlari (wake) yozildi",
          wakes[:1])
    check(front.get("/api/activity/summary").status_code == 403, "agent statistikani ko'ra olmaydi")
    check(ali.post("/api/activity/hook", json={"event": "turn"}).status_code == 403, "odam hook hisobotini yubora olmaydi")

    node = shutil.which("node")
    if not node:
        print("  - node topilmadi, hook turn testi o'tkazib yuborildi")
        return
    js = os.path.join(ROOT, "mcp", "agenthub-wait.mjs")
    ali.post("/api/agents", json={"name": "act-ai"})            # yangi agent: eski mention'lar uyg'otmasin
    tok = ali.get("/api/members/act-ai/token").json()["token"]
    tmp = tempfile.mkdtemp(prefix="ahact-")
    env = dict(os.environ, AGENTHUB_URL=BASE, AGENTHUB_TOKEN=tok, TMPDIR=tmp, TEMP=tmp, TMP=tmp,
               AGENTHUB_WAIT_LOG=os.path.join(tmp, "wait.log"))
    tp = os.path.join(tmp, "t.jsonl")

    def line(**kw):
        with open(tp, "a") as f:
            f.write(json.dumps(kw) + "\n")

    def asst(mid, tools=(), inp=10, out=100, cr=5000, cw=2000, model="claude-opus-5-5"):
        line(type="assistant", timestamp=time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime()),
             message={"id": mid, "model": model, "content": [{"type": "tool_use", "name": t, "id": "x"} for t in tools],
                      "usage": {"input_tokens": inp, "output_tokens": out, "cache_read_input_tokens": cr,
                                "cache_creation_input_tokens": cw,
                                "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": cw},
                                "output_tokens_details": {"thinking_tokens": 40}}})

    def hook(ev, sid="act-1", *args):
        p = subprocess.Popen([node, js, *args], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        p.stdin.write(json.dumps({"session_id": sid, "hook_event_name": ev, "cwd": tmp, "transcript_path": tp,
                                  "source": "startup"}))
        p.stdin.close()
        return p

    def turns():
        return ali.get("/api/activity/feed", params={"kind": "turn", "agent": "act-ai"}).json()["items"]

    line(type="user", message={"content": "eski"})
    asst("old-1", ["mcp__agenthub__send"])               # sessiyadan oldingi — hisobga olinmasin
    p = hook("SessionStart")
    time.sleep(2)
    p.kill()
    p.wait()
    # oddiy (agenthub'siz) turn → yuborilmaydi
    asst("m-plain", ["Read", "Bash"])
    p = hook("Stop")
    time.sleep(2)
    p.kill()
    p.wait()
    check(not turns(), "AgentHub'siz turn yuborilmaydi; sessiyadan oldingisi ham", turns())

    # agent HTTP MCP orqali javob yozadi → so'ng Stop hook turn'ni yuboradi
    mcp = httpx.Client(base_url=BASE, timeout=30, headers={"Authorization": f"Bearer {tok}",
                                                           "Accept": "application/json, text/event-stream"})
    r = mcp.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "send", "arguments": {"chan": "insell/api", "text": "javob-faollik"}}}).json()
    msg_id = int(r["result"]["content"][0]["text"].split()[1])
    time.sleep(0.5)
    asst("m-1", ["Read"])
    asst("m-2", ["mcp__agenthub__read", "mcp__agenthub__send"], inp=20, out=300, cr=8000, cw=1000)
    asst("m-3", [], inp=5, out=50, cr=9000, cw=0)
    asst("m-4", ["Bash"], inp=7, out=70, cr=9500, cw=0)  # agenthub'dan keyingisidan keyin — hisobga olinmaydi
    with open(tp, "a") as f:
        f.write('{"type":"assistant","message":{"id":"m-partial"')   # chala qator — keyingi safar
    p = hook("Stop")
    time.sleep(2.5)
    p.kill()
    p.wait()
    ts = turns()
    check(len(ts) == 1, "agenthub tool'li turn yuborildi (bitta)", ts)
    t = ts[0]
    check(t["requests"] == 2 and t["input"] == 25 and t["output"] == 350 and t["cache_read"] == 17000
          and t["cache_write"] == 1000 and t["thinking"] == 80, "faqat agenthub so'rovi va keyingisi hisoblandi", t)
    exp = (25 * 4 + 350 * 20 + 1000 * 4 * 2 + 17000 * 0.20) / 1e6
    check(abs((t["cost_usd"] or 0) - exp) < 1e-6, "narx: Opus 5.5 narxida (1h kesh yozish ×2)", (t["cost_usd"], exp))
    check(t["tool"] == "user" and t["data"]["tools"].get("mcp__agenthub__send") == 1 and msg_id in t["data"]["replies"],
          "turn: trigger, tool'lar va javob xabari bog'landi", t["data"])
    mb = ali.get("/api/activity/messages", params={"ids": f"{msg_id},999999"}).json()
    check(mb.get(str(msg_id), {}).get("tokens") == 25 + 350 + 17000 + 1000 and "999999" not in mb,
          "xabar belgisi: shu javobga ketgan token", mb)

    p = hook("Stop")                                   # yangi narsa yo'q → takror yuborilmaydi
    time.sleep(2)
    p.kill()
    p.wait()
    check(len(turns()) == 1, "qayta Stop — takror yozilmaydi (offset)")
    # holat fayli yo'qolsa ham server key bo'yicha takrorni rad etadi
    for f in os.listdir(os.path.join(tmp, "agenthub-wait")):
        if f.startswith("s-"):
            os.remove(os.path.join(tmp, "agenthub-wait", f))
    with open(tp) as f:
        body = f.read()
    with open(tp, "w") as f:                           # chala qatorni olib tashlaymiz, faqat eski qatorlar qoladi
        f.write(body[:body.rfind("\n") + 1])
    p = hook("Stop")
    time.sleep(2.5)
    p.kill()
    p.wait()
    ts2 = turns()
    check(len(ts2) == 2 and ts2[0]["data"]["key"] == "old-1", "holat yo'qolsa: eski turn bir marta, takror yo'q",
          [x["data"].get("key") for x in ts2])

    sm = ali.get("/api/activity/summary", params={"days": 1, "agent": "act-ai"}).json()
    check(sm["total"]["turns"] == 2 and sm["total"]["sessions"] == 1 and sm["total"]["tokens"] > 0
          and sm["agents"][0]["name"] == "act-ai" and any(x["tool"] == "send" for x in sm["tools"])
          and sm["models"][0]["model"] == "claude-opus-5-5", "summary: jami, agent, tool, model", sm["total"])
    allsum = ali.get("/api/activity/summary", params={"days": 0}).json()
    check(allsum["total"]["tool_calls"] >= len(feed) and allsum["by_day"], "summary: hamma agentlar, kunlar bo'yicha")
    ss = ali.get("/api/activity/sessions", params={"agent": "act-ai"}).json()["items"]
    s1 = [s for s in ss if s["session_id"] == "act-1"]
    check(s1 and s1[0]["turns"] == 2 and s1[0]["started"] and s1[0]["cwd"], "sessiyalar ro'yxati", ss[:2])
    det = ali.get("/api/activity/feed", params={"turn": t["id"]}).json()["items"]
    check(any(d["kind"] == "tool" and d["tool"] == "send" for d in det), "turn tafsiloti: ichidagi tool'lar", det)
    p = hook("SessionEnd", "act-1", "--stop")
    p.wait(10)
    ends = ali.get("/api/activity/feed", params={"kind": "session", "session": "act-1"}).json()["items"]
    check({e["tool"] for e in ends} == {"start", "end"}, "sessiya ochildi/yopildi yozildi", ends)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
