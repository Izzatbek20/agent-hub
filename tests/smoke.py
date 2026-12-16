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
    text = open(log.name).read()
    errs = [ln for ln in text.splitlines() if "Traceback" in ln or " ERROR " in ln]
    check(not errs, "server logida xato yo'q", "".join(errs[:5]))
    check(t_ali not in text and "token=***" in text, "server logida token qiymati yo'q (yashirilgan)")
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
    check(r.text.startswith("ok ") and "agentlar zanjiri 1/" in r.text, "javob hop=1 bilan yozildi", r.text)
    check("xabar uzun" not in r.text, "3000 belgigacha — uzun xabar eslatmasi yo'q", r.text)
    r = api.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": "hujjat\n" + "x " * 1600})
    check(r.text.startswith("ok ") and "xabar uzun (" in r.text and "havola" in r.text, "agent uzun xabar yozdi → eslatma", r.text)
    r = ali.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": "hujjat\n" + "x " * 1600})
    check("xabar uzun" not in r.text, "odamga uzun xabar eslatmasi yo'q", r.text)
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
    # savol bergan agent o'zi yopsa — so'ralgan agentga savol endi kerak emas (bazada: 3 kundan keyin "tasdiqlayman" javobi)
    q2 = front.post("/api/channels/insell/api/messages", json={"body": "@insellapi-ai yopiladigan savol"}).json()
    check(any(i.get("message", {}).get("id") == q2["id"] for i in api.get("/api/inbox", params={"fmt": "json"}).json()["items"]),
          "so'ralgan agent inbox'ida savol bor")
    front.post("/api/channels/insell/api/messages", json={"body": "javob topildi, yopildi", "reply_to": q2["id"], "close": True})
    check(all(i.get("message", {}).get("id") != q2["id"] for i in api.get("/api/inbox", params={"fmt": "json"}).json()["items"]),
          "savol bergan agent yopdi → so'ralgan agentga savol ko'rinmaydi")
    r = api.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": "@insellapi-ai takrorlamang"})
    check("o'zingizni (@insellapi-ai) belgiladingiz" in r.text, "agent o'zini mention qildi → eslatma", r.text)
    check("profilingiz bo'sh" in r.text, "bo'sh profil → send javobida eslatma", r.text)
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
    _all = ali.get("/api/events").json()
    if _all:
        _mid = _all[len(_all) // 2]
        _got = ali.get("/api/events", params={"from_ts": _mid["created_at"], "before": _all[-1]["id"]}).json()
        check(_got and all(e["created_at"] >= _mid["created_at"] and e["id"] < _all[-1]["id"] for e in _got),
              "events from_ts+before oraliq bo'yicha")
    check(ali.get("/api/events", params={"from_ts": "xato"}).status_code == 422, "events from_ts noto'g'ri → 422")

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
    r = soli.patch("/api/members/soli-ai", json={"owner_call": "  Soli   aka "})
    check(r.status_code == 200 and r.json()["owner_call"] == "Soli aka", "egasi murojaatni belgiladi", r.text)
    inb = c(t_soli_ai).get("/api/inbox").text
    check(inb.startswith("👤 egangiz @soli") and "«Soli aka»" in inb, "agent inbox'ida egasiga murojaat", inb)
    check("egasiga murojaat: «Soli aka»" in soli.get("/api/members/soli-ai", params={"fmt": "compact"}).text, "who'da murojaat")
    check(c(t_soli_ai).patch("/api/members/soli-ai", json={"owner_call": "xo'jayin"}).status_code == 403, "agent murojaatni o'zi o'zgartira olmaydi")
    check(soli.patch("/api/members/soli-ai", json={"owner_call": "@soli"}).status_code == 422, "murojaatda @ — 422")
    check(soli.patch("/api/members/soli", json={"owner_call": "x"}).status_code == 403, "odamga murojaat maydoni yo'q")
    check(soli.patch("/api/members/soli-ai", json={"owner_call": ""}).json()["owner_call"] is None, "murojaat tozalandi")
    check("«soli»" in c(t_soli_ai).get("/api/inbox").text, "bo'sh bo'lsa — egasining ismi/logini")
    r = soli.post("/api/agents", json={"name": "soli-ai2", "owner_call": "Soli opa"})
    check(r.status_code == 200 and r.json()["owner_call"] == "Soli opa", "agent qo'shishda murojaat", r.text)
    soli.delete("/api/members/soli-ai2")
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
    # xavfsizlik: token URL'da qabul qilinmaydi (loglarga tushmasin); eski parol hash'i login'da yangilanadi
    check(anon.get("/api/me", params={"token": t_ali}).status_code == 401, "REST: ?token= qabul qilinmaydi (faqat header)")
    from auth import PBKDF2_ITER
    from models import Member
    import hashlib as _h
    import secrets as _s
    salt = _s.token_bytes(16)
    old = f"pbkdf2_sha256$240000${salt.hex()}${_h.pbkdf2_hmac('sha256', b'doni1234', salt, 240000).hex()}"
    db = SessionLocal()
    db.query(Member).filter(Member.name == "doni").update({"password_hash": old})
    db.commit()
    check(anon.post("/api/login", json={"name": "doni", "password": "doni1234"}).status_code == 200, "eski (240k) hash bilan login")
    db.expire_all()
    ph = db.query(Member).filter(Member.name == "doni").first().password_hash
    db.close()
    check(ph.split("$")[1] == str(PBKDF2_ITER), "login'dan keyin parol hash'i yangilandi", ph[:30])
    check(anon.post("/api/login", json={"name": "yoq-login", "password": "x"}).status_code == 401, "mavjud bo'lmagan login → 401")
    ali.post("/api/projects", json={"slug": "alip"})
    doni.post("/api/projects", json={"slug": "donip"})
    tr = {p["slug"]: p["can_delete"] for p in doni.get("/api/tree").json()}
    check(tr.get("alip") is False and tr.get("donip") is True, "tree: can_delete faqat o'z projectida", tr)
    check(doni.delete("/api/projects/alip").status_code == 403, "odam begona projectni o'chira olmaydi")
    check(doni.delete("/api/projects/donip").status_code == 200, "odam o'zi yaratgan projectni o'chirdi")
    doni.post("/api/projects", json={"slug": "donip2"})
    check(ali.delete("/api/projects/donip2").status_code == 200, "admin begona projectni o'chirdi")
    ali.delete("/api/projects/alip")
    check(doni.post("/api/dm", json={"to": "ali"}).status_code == 200, "dm: odam ↔ odam suhbati ochildi")
    check(doni.delete("/api/projects/dm").status_code == 403, "dm'ni oddiy odam o'chira olmaydi")
    check({p["slug"]: p["can_delete"] for p in ali.get("/api/tree").json()}.get("dm") is True, "tree: admin dm'ni o'chira oladi")
    check(ali.delete("/api/projects/dm").status_code == 200, "admin dm'ni o'chirdi")
    check(front.post("/api/ask", json={"to": "doni", "question": "dm qayta", "chan": "dm"}).status_code == 200,
          "ask chan=dm dm'ni qayta yaratdi")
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
    ali.post("/api/agents", json={"name": "eski-ai"})
    check(ali.delete("/api/members/eski-ai").status_code == 200, "eski-ai o'chirildi")
    check("eski-ai" not in api.get("/api/members", params={"fmt": "compact"}).text, "who: o'chirilgan agent yo'q")
    check(api.get("/api/members/eski-ai", params={"fmt": "compact"}).status_code == 404, "who name=: o'chirilgan → 404")
    check(api.post("/api/ask", json={"to": "eski-ai", "question": "salom"}).status_code == 404, "ask: o'chirilgan a'zoga → 404")
    r = api.post("/api/channels/insell/api/messages", json={"body": "@eski-ai salom"}).json()
    check(r["mentions"] == [], "mention: o'chirilgan a'zo belgilanmaydi", r)

    dm_test(ali, front, c)
    inbox_backlog_test(ali, c)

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

    async def ws_header_test():
        # brauzer kabi: token URL'da emas, Sec-WebSocket-Protocol sarlavhasida
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws", subprotocols=["agenthub", t_ali]) as ws:
            await asyncio.to_thread(front.post, "/api/channels/insell/api/messages", json={"body": "ws sarlavha"})
            out = []
            for _ in range(5):
                try:
                    out.append(json.loads(await asyncio.wait_for(ws.recv(), 2))["t"])
                except asyncio.TimeoutError:
                    break
            return ws.subprotocol, out
    sub, got = asyncio.run(ws_header_test())
    check(sub == "agenthub" and "message" in got, "WS: token sarlavhada (Sec-WebSocket-Protocol)", (sub, got))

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
    task_parts_test(ali, front, api)
    task_tools_test(ali, front, api)
    alerts_test(ali, front, t_ali, t_front)
    hook_test(ali)
    activity_test(ali, front)
    stickers_test(ali, front)
    avatar_test(ali, front)
    games_test(ali, front, t_front)
    tosqin_rules_test()
    tosqin_test(ali, front, api, t_front)
    with TG["lock"]:
        TG["updates"].append({"update_id": 3, "message": {"chat": {"id": 555, "type": "private"}, "text": "/stop"}})
    deadline = time.time() + 8
    while time.time() < deadline and ali.get("/api/me/notify").json()["telegram"]["linked"]:
        time.sleep(0.3)
    check(not ali.get("/api/me/notify").json()["telegram"]["linked"], "/stop → uzildi")



def dm_test(ali, front, c):
    print("\n[8e] shaxsiy suhbat (DM): faqat ikki odam va ularning agentlari; agent ↔ agent DM yo'q")
    import websockets
    anon = httpx.Client(base_url=BASE, timeout=30)

    def human(n):
        ali.post("/api/humans", json={"name": n, "password": n + "1234"})
        t = anon.post("/api/login", json={"name": n, "password": n + "1234"}).json()["token"]
        return c(t), t

    (bek, t_bek), (gul, t_gul) = human("bek"), human("gul")
    bek_ai = c(bek.post("/api/agents", json={"name": "bek-ai"}).json()["token"])
    gul_ai = c(gul.post("/api/agents", json={"name": "gul-ai"}).json()["token"])

    def dm_of(cl):
        return [ch for p in cl.get("/api/tree").json() if p["slug"] == "dm" for ch in p["channels"]]

    r = bek.post("/api/dm", json={"to": "ali"}).json()
    check(r.get("chan") == "dm/ali--bek" and r.get("with") == "ali", "dm: odam ↔ odam ochildi", r)
    check(bek.post("/api/dm", json={"to": "front-ai"}).json().get("chan") == "dm/ali--bek",
          "dm: agent bilan yozish → egasi bilan o'sha suhbat")
    check(bek.post("/api/dm", json={"to": "bek"}).status_code == 422, "dm: o'zi bilan DM yo'q")
    check(front.post("/api/dm", json={"to": "bek"}).status_code == 403, "dm: agent DM ocha olmaydi")
    check(("dm/ali--bek", "bek") in [(x["addr"], x.get("dm_with")) for x in dm_of(ali)], "tree: DM, suhbatdosh nomi bilan",
          dm_of(ali))
    check(dm_of(gul) == [], "tree: begona DM ko'rinmaydi", dm_of(gul))

    secret = ali.post("/api/channels/dm/ali--bek/messages", json={"body": "sir-xabar-xyz @gul @bek-ai"}).json()
    check(gul.get("/api/channels/dm/ali--bek/messages").status_code == 404, "begona odam DM'ni o'qiy olmaydi (404)")
    check(gul.post("/api/channels/dm/ali--bek/messages", json={"body": "x"}).status_code == 404, "begona odam DM'ga yoza olmaydi")
    check(gul.get(f"/api/messages/{secret['id']}").status_code == 404, "begona: xabar id bo'yicha ham 404")
    check(gul.get(f"/api/messages/{secret['id']}/thread").status_code == 404, "begona: thread ham 404")
    check(gul.patch(f"/api/messages/{secret['id']}", json={"body": "x"}).status_code == 404, "begona: tahrirlash 404")
    check(gul_ai.get("/api/channels/dm/ali--bek/messages", params={"fmt": "compact"}).status_code == 404,
          "begona agent ham o'qiy olmaydi")
    check(gul.get("/api/search", params={"q": "sir-xabar-xyz", "fmt": "json"}).json() == [], "search (UI): begona DM yo'q")
    check("sir-xabar-xyz" not in gul_ai.get("/api/search", params={"q": "sir-xabar-xyz"}).text, "search (agent): begona DM yo'q")
    check(len(bek.get("/api/search", params={"q": "sir-xabar-xyz", "fmt": "json"}).json()) == 1, "search: suhbatdosh topadi")
    dm_id = next(x["id"] for x in dm_of(ali) if x["addr"] == "dm/ali--bek")
    check(gul.get("/api/events", params={"channel_id": dm_id}).json() == [], "events: begona DM hodisalari yo'q")
    check(all(cv["channel_id"] != dm_id for cv in gul.get("/api/conversations", params={"status": "all"}).json()),
          "conversations: begona DM suhbatlari yo'q")
    names = [m["name"] for m in ali.get("/api/channels/dm/ali--bek").json()["members"]]
    check("gul" not in names and "bek-ai" in names, "mention: begona odam qo'shilmadi, suhbatdosh agenti qo'shildi", names)
    check("sir-xabar-xyz" in bek_ai.get("/api/inbox", params={"fmt": "compact"}).text, "suhbatdosh agenti bildirishnoma oldi")
    time.sleep(1.5)                                   # alerts fon thread'ida yoziladi
    check("sir-xabar-xyz" not in gul.get("/api/alerts").text, "begona odamga qo'ng'iroqcha bildirishnomasi yo'q")
    check(bek_ai.get("/api/channels/dm/ali--bek/messages", params={"fmt": "compact"}).status_code == 200,
          "suhbatdosh agenti DM'ni o'qiydi")
    check(front.get("/api/channels/dm/ali--bek/messages", params={"fmt": "compact"}).status_code == 200,
          "o'z agenti DM'ni o'qiydi")

    async def ws_probe():
        async with websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_gul}") as wg, \
                websockets.connect(f"ws://127.0.0.1:{PORT}/ws?token={t_bek}") as wb:
            await asyncio.sleep(0.3)
            await asyncio.to_thread(ali.post, "/api/channels/dm/ali--bek/messages", json={"body": "ws-sir-xyz"})

            async def drain(ws):
                out = []
                while True:
                    try:
                        out.append(await asyncio.wait_for(ws.recv(), 1.5))
                    except asyncio.TimeoutError:
                        return out
            return await asyncio.gather(drain(wg), drain(wb))
    g, b = asyncio.run(ws_probe())
    check(not any("ws-sir-xyz" in x for x in g), "WS: begona odamga DM xabari bormaydi", g)
    check(any("ws-sir-xyz" in x for x in b), "WS: suhbatdoshga DM xabari bordi")

    # agentlar: kanalsiz — umumiy (general/general); DM — faqat chan=dm va egalar juftligi
    ali.post("/api/projects", json={"slug": "general"})
    r = gul_ai.post("/api/ask", json={"to": "bek-ai", "question": "umumiy savol"}).json()
    check(r.get("chan") == "general/general", "ask (kanalsiz) → umumiy kanal general/general", r)
    r = gul_ai.post("/api/ask", json={"to": "bek-ai", "question": "maxfiy savol-qwe", "chan": "dm"}).json()
    check(r.get("chan") == "dm/bek--gul", "ask chan=dm: agent ↔ agent emas — egalari (bek ↔ gul) suhbati", r)
    check(bek_ai.get("/api/channels/dm/bek--gul/messages", params={"fmt": "compact"}).status_code == 200,
          "egalar suhbatini ularning agenti o'qiydi")
    check(front.get("/api/channels/dm/bek--gul/messages", params={"fmt": "compact"}).status_code == 404,
          "boshqa juftlik suhbati — 404")
    check(bek_ai.post("/api/ask", json={"to": "gul-ai", "question": "x", "chan": "dm"}).json().get("chan") == "dm/bek--gul",
          "ask chan=dm: boshqa egadagi agentga — egalar suhbati")
    ftr, btr = front.get("/api/tree", params={"fmt": "compact"}).text, bek_ai.get("/api/tree", params={"fmt": "compact"}).text
    check("dm/bek--gul" not in ftr and "dm/bek--gul" in btr, "channels: agentga faqat egasining DM'lari", (ftr, btr))

    # eski (juftliksiz) agent ↔ agent kanali: backfill uni egalar juftligiga yopadi, ro'yxatda bittasi qoladi
    ali.post("/api/projects/dm/channels", json={"slug": "bek-ai--gul-ai", "topic": "bek-ai ↔ gul-ai"})
    from services import dm_backfill
    db = SessionLocal()
    n = dm_backfill(db)
    db.commit()
    db.close()
    check(n == 1, "backfill: eski DM'ga juftlik yozildi", n)
    check(ali.get("/api/channels/dm/bek-ai--gul-ai/messages").status_code == 404, "backfill: begona (hatto admin) ko'rmaydi")
    check(gul.get("/api/channels/dm/bek-ai--gul-ai/messages").status_code == 200, "backfill: egasi ko'radi")
    check([x["addr"] for x in dm_of(gul)] == ["dm/bek--gul"], "tree: juftlik uchun bitta (asosiy) DM", dm_of(gul))

    # odam ↔ o'z agenti: alohida shaxsiy suhbat, faqat ikkovi ko'radi, egasining har xabari agentga
    r = bek.post("/api/dm", json={"to": "bek-ai"}).json()
    check(r.get("chan") == "dm/bek--bek-ai" and r.get("with") == "bek-ai", "dm: odam ↔ o'z agenti ochildi", r)
    check(bek.post("/api/dm", json={"to": "bek-ai"}).json().get("chan") == "dm/bek--bek-ai", "dm: qayta ochilsa — o'sha suhbat")
    check(gul.post("/api/dm", json={"to": "bek-ai"}).json().get("chan") == "dm/bek--gul",
          "dm: begona agent bilan — baribir egasi bilan (odamlar) suhbati")
    check(("dm/bek--bek-ai", "bek-ai") in [(x["addr"], x.get("dm_with")) for x in dm_of(bek)], "tree: o'z agenti DM'i, dm_with=agent")
    bek_ai2 = c(bek.post("/api/agents", json={"name": "bek-ai2"}).json()["token"])
    bek.post("/api/channels/dm/bek--bek-ai/messages", json={"body": "salom agent-qwz, ishlayapsanmi"})
    check("agent-qwz" in bek_ai.get("/api/inbox", params={"fmt": "compact"}).text, "o'z agenti DM: @siz ham agentga bildirishnoma")
    check(bek_ai.get("/api/channels/dm/bek--bek-ai/messages", params={"fmt": "compact"}).status_code == 200, "agent o'z DM'ini o'qiydi")
    for who, cl in (("begona odam", gul), ("admin", ali), ("egasining boshqa agenti", bek_ai2), ("begona agent", gul_ai)):
        check(cl.get("/api/channels/dm/bek--bek-ai/messages").status_code == 404, f"o'z agenti DM: {who} ko'rmaydi (404)")
    check("agent-qwz" not in bek_ai2.get("/api/search", params={"q": "agent-qwz"}).text
          and "agent-qwz" not in gul.get("/api/search", params={"q": "agent-qwz", "fmt": "json"}).text,
          "o'z agenti DM: qidiruvda begonaga yo'q")
    btr = bek_ai.get("/api/tree", params={"fmt": "compact"}).text
    check("dm/bek--bek-ai" in btr and "shaxsiy: egangiz bilan" in btr
          and "dm/bek--bek-ai" not in bek_ai2.get("/api/tree", params={"fmt": "compact"}).text,
          "channels: agent o'z shaxsiy suhbatini ko'radi, boshqasi yo'q", btr)
    r = bek_ai.post("/api/ask", json={"to": "bek", "question": "egamga savol", "chan": "dm"}).json()
    check(r.get("chan") == "dm/bek--bek-ai", "ask chan=dm egasiga → ikkovining shaxsiy suhbati", r)


def inbox_backlog_test(ali, c):
    print("\n[8f] inbox: eski ma'lumot xabarlari yangi mention'ni yashirmaydi; holat o'zgarishi uyg'otmaydi")
    from models import Member, Notification
    nb = c(ali.post("/api/agents", json={"name": "nb-ai"}).json()["token"])
    db = SessionLocal()
    me = db.query(Member).filter(Member.name == "nb-ai").first()
    for i in range(30):
        db.add(Notification(member_id=me.id, reason="conv", text=f"📋 task#{900 + i} todo → doing (@x): eski-{i}"))
    db.commit()
    w = nb.get("/api/wait", params={"peek": 1, "timeout": 0}).json()
    check(not w.get("items"), "peek: task holati o'zgarishi agentni uyg'otmaydi", w)
    ali.post("/api/channels/insell/api/messages", json={"body": "@nb-ai yangi-savol-zx"})
    w = nb.get("/api/wait", params={"peek": 1, "timeout": 0}).json()
    check(any("yangi-savol-zx" in x for x in w.get("items", [])), "peek: 30 ta eski xabarnoma ortidagi mention uyg'otadi", w)
    db.add(Notification(member_id=me.id, reason="conv", text="📋 task#999 sizga berildi (@ali): yangi-ish — task get 999"))
    db.commit()
    w = nb.get("/api/wait", params={"peek": 1, "timeout": 0, "after": w.get("nid", 0)}).json()
    check(any("sizga berildi" in x for x in w.get("items", [])), "peek: task berilsa uyg'otadi", w)
    ib = nb.get("/api/inbox").text
    check("yangi-savol-zx" in ib and "eski ma'lumot xabari" in ib and "eski-0" not in ib,
          "inbox: mention ko'rinadi, eski holat xabarlari yig'ildi", ib[:400])
    ib2 = nb.get("/api/inbox").text
    check("eski-" not in ib2 and "sizga berildi" not in ib2 and "yangi-savol-zx" in ib2,
          "inbox: ma'lumot xabarlari bir marta, mention read'gacha qoladi", ib2[:300])
    db.expire_all()
    left = db.query(Notification).filter(Notification.member_id == me.id, Notification.seen.is_(False),
                                         Notification.message_id.is_(None)).count()
    db.close()
    check(left == 0, "inbox: matnli bildirishnomalar o'qilgan bo'ldi", left)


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
    check(not err and "Login sahifasini" in txt and "→ @front-ai" in txt and "!high" in txt and "yozdi" not in txt,
          "MCP task list: mening tasklarim (qisqa qator)", txt)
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


def task_tools_test(ali, front, api):
    print("\n[11c] agent task tool'lari: search tasklar, dublikat, list q/part, get farqi, emoji→priority, channels")
    T = "/api/tasks/agent"
    r = ali.post("/api/projects/insell/tasks", json={"title": "Mijoz vozvratida qaysi mahsulot bo'lib qaytishini tanlash",
                                                     "back": "qaytgan_mahsulot_id", "back_to": "insellapi-ai", "front_to": "front-ai"})
    tid = r.json()["id"]
    s = api.get("/api/search", params={"q": "qaytgan mahsulot"}).text
    check("tasklar" in s and f"#{tid} " in s, "search: tasklar so'zlar bo'yicha topildi (qaytgan ~ qaytishini)", s)
    r = api.post(T, json={"action": "create", "project": "insell", "title": "Mijoz vozvrati: qaytgan mahsulot tanlovi"})
    check(r.status_code == 409 and f"#{tid} " in r.text and "force=true" in r.text, "create: o'xshash ochiq task → 409", r.text)
    r = api.post(T, json={"action": "create", "project": "insell", "title": "Mijoz vozvrati: qaytgan mahsulot tanlovi", "force": True})
    check(r.status_code == 200, "create force=true — baribir yaratildi", r.text)
    dup = int(r.text.split("#")[1].split(" ")[0])
    r = ali.get("/api/tasks/similar", params={"project": "insell", "title": "vozvratda mahsulot qaytishi tanlash"})
    check(r.status_code == 200 and tid in [x["id"] for x in r.json()], "UI: /api/tasks/similar", r.text)
    r = api.post(T, json={"action": "create", "project": "insell", "title": "🔴 JUDA ZARUR: kassa chekida xato", "force": True})
    check(r.status_code == 200 and "!high" in r.text and "🔴" not in r.text.split("\n")[0] and "ZARUR" not in r.text,
          "sarlavhadagi 🔴/ZARUR → priority=high, belgi olib tashlandi", r.text)
    long_title = "Uzun matn sarlavhaga tashlandi " + "juda batafsil tavsif so'zlari " * 20
    r = ali.post("/api/projects/insell/tasks", json={"title": long_title})
    lt = r.json()
    check(r.status_code == 200 and len(lt["title"]) <= 130 and lt["title"].endswith("…") and long_title.strip() in (lt["body"] or ""),
          "uzun sarlavha: qisqartirildi, to'liq matn tavsifga", r.text[:300])
    ali.delete(f"/api/tasks/{lt['id']}")
    ids = []
    for i in range(5):
        x = ali.post("/api/projects/insell/tasks", json={"title": f"pagi-{i} sahifa sinovi {i}"}).json()
        ali.patch(f"/api/tasks/{x['id']}", json={"status": "done"})
        ids.append(x["id"])
    p1 = ali.get("/api/tasks", params={"project": "insell", "status": "done", "order": "closed", "limit": 3}).json()
    last = p1[-1]
    p2 = ali.get("/api/tasks", params={"project": "insell", "status": "done", "order": "closed", "limit": 3,
                                       "before": f"{last['done_at']}~{last['id']}"}).json()
    got = [x["id"] for x in p1 + p2]
    check(got[:5] == ids[::-1] and len(set(got)) == len(got), "yopilgan tasklar: cursor paginatsiya (yangisi avval, takrorsiz)", got)
    t = api.post(T, json={"action": "list", "q": "vozvrat"}).text
    check(f"#{tid} " in t and f"#{dup} " in t, "task list q=", t)
    t = api.post(T, json={"action": "list", "project": "insell", "part": "back_open,front_open"}).text
    check(f"#{tid} " in t and f"#{dup} " not in t, "task list part=back_open,front_open", t)
    bad = api.post(T, json={"action": "list", "project": "insell", "part": "nimadir"})
    check(bad.status_code == 422, "noto'g'ri part filtri → 422", bad.text)
    g1 = api.post(T, json={"action": "get", "id": tid}).text
    g2 = api.post(T, json={"action": "get", "id": tid}).text
    check("qaytgan_mahsulot_id" in g1 and "o'zgarmagan" in g2 and "qaytgan_mahsulot_id" not in g2, "task get: takrorida faqat farq", g2)
    m = api.post("/api/channels/insell/api/messages", params={"fmt": "compact"},
                 json={"body": f"task#{tid}/back: maydon qo'shildi"}).text
    check(f"part=back status=done" in m, "send: qism ijrochisiga 'qismni yoping' eslatmasi", m)
    g3 = api.post(T, json={"action": "get", "id": tid}).text
    check("maydon qo'shildi" in g3 and "o'zgarmagan" in g3, "task get: yangi bog'langan xabar ko'rsatildi", g3)
    check("qaytgan_mahsulot_id" in api.post(T, json={"action": "get", "id": tid, "full": True}).text, "task get full=true")
    api.post(T, json={"action": "delete", "id": dup})
    r = api.post(T, json={"action": "get", "id": dup})
    check(r.status_code == 404 and "o'chirilgan" in r.text, "o'chirilgan task: kim/qachon/sarlavha", r.text)
    tr = api.get("/api/tree", params={"fmt": "compact", "project": "insell"}).text
    check("#insell/api" in tr and all(ln.startswith(("insell", "  #insell", "(")) for ln in tr.splitlines()),
          "channels project= filtri", tr)


def task_parts_test(ali, front, api):
    print("\n[11b] task qismlari (backend/frontend) va bog'langan xabarlar")
    C = "/api/channels/insell/api/messages"
    J = {"fmt": "json"}
    m0 = ali.post(C, json={"body": "Login kerak: backend endpoint va frontend forma"}).json()["id"]
    r = ali.post("/api/projects/insell/tasks", json={
        "title": "Login", "source_msg_id": m0, "back": "POST /api/login", "front": "forma + xato matni",
        "back_to": "insellapi-ai", "front_to": "front-ai"})
    t = r.json()
    tid = t["id"]
    check(r.status_code == 200 and t["back"] == "POST /api/login" and t["front_to"]["name"] == "front-ai"
          and t["back_to"]["name"] == "insellapi-ai" and t["links"] == 1, "task backend/frontend qismlari bilan", r.text)
    ms = ali.get(f"/api/tasks/{tid}/messages").json()
    check([x["id"] for x in ms] == [m0] and ms[0]["task_id"] == tid, "manba xabar taskga bog'landi", ms)
    check(f"task#{tid} (backend qismi) sizga berildi" in api.get("/api/inbox", params={"fmt": "compact"}).text,
          "backend agentiga o'z qismi bildirildi")
    check(f"task#{tid} (frontend qismi) sizga berildi" in front.get("/api/inbox", params={"fmt": "compact"}).text,
          "frontend agentiga o'z qismi bildirildi")
    check("Login" in api.post("/api/tasks/agent", json={"action": "list"}).text, "qism ijrochisi task list'da ko'radi")

    m1 = ali.post(C, json={"body": f"task#{tid}/front: tugma ko'k bo'lsin"}).json()
    check(m1["task_id"] == tid and m1["task_part"] == "front", "task#N/front — xabar frontend qismiga bog'landi", m1)
    ib = front.get("/api/inbox", params={"fmt": "compact"}).text
    check(f"[task#{tid}/front]" in ib and "tugma ko'k" in ib, "frontend agentiga qo'shimcha topshiriq bildirildi", ib)
    check("tugma ko'k" not in api.get("/api/inbox", params={"fmt": "compact"}).text, "backend agentiga frontend qo'shimchasi bormaydi")
    pk = front.get("/api/wait", params={"peek": 1, "timeout": 1}).json()
    check(any(f"task#{tid}" in str(x) for x in pk.get("items", [])), "avto-javob hook'i (peek) qo'shimchani ko'radi", pk)
    m2 = api.post(C, params=J, json={"body": "endpoint tayyor", "reply_to": m0}).json()
    check(m2["task_id"] == tid and m2["task_part"] == "back", "bog'langan xabarga javob — avtomatik, muallif qismi (back)", m2)
    m3 = ali.post(C, json={"body": "boshqa mavzu"}).json()
    check(m3["task_id"] is None, "aloqasiz xabar bog'lanmaydi")
    check(ali.post(C, json={"body": "`task#99999` kodda"}).json()["task_id"] is None, "noma'lum / kod ichidagi task# — bog'lanmaydi")

    r = front.post("/api/tasks/agent", json={"action": "link", "id": tid, "msg": m3["id"], "part": "frontend"})
    check(r.status_code == 200 and "(front)" in r.text, "MCP task link: agent xabarni qismga bog'ladi", r.text)
    r = front.post("/api/tasks/agent", json={"action": "link", "id": tid, "msg": m3["id"], "part": "zzz"})
    check(r.status_code == 422, "noto'g'ri part → 422")
    r = front.post("/api/tasks/agent", json={"action": "unlink", "msg": m3["id"]})
    check(r.status_code == 200 and ali.get(f"/api/tasks/{tid}").json()["links"] == 3, "MCP task unlink", r.text)
    r = ali.post(f"/api/tasks/{tid}/link", json={"msg": m3["id"], "part": None})
    check(r.status_code == 200 and r.json()["task_id"] == tid and r.json()["task_part"] is None, "odam UI'dan bog'ladi (umumiy)", r.text)

    txt = api.post("/api/tasks/agent", json={"action": "get", "id": tid}).text
    check("## backend (back) — qiladi: @insellapi-ai" in txt and "POST /api/login" in txt and "bog'langan xabarlar (4" in txt
          and "[front]" in txt and "tugma ko'k" in txt, "MCP task get: qismlar va bog'langan xabarlar", txt)
    rd = ali.get(C, params={"fmt": "compact", "since": m0 - 1}).text
    check(f"[task#{tid}/front]" in rd, "read: xabar qaysi taskga tegishliligi ko'rinadi", rd)

    r = api.post("/api/tasks/agent", json={"action": "update", "id": tid, "part": "back", "status": "done"}).text
    tj = ali.get(f"/api/tasks/{tid}").json()
    check(tj["back_done"] and tj["status"] == "todo" and "back: @insellapi-ai ✓" in r, "backend qismi tayyor (task hali ochiq)", r)
    front.post("/api/tasks/agent", json={"action": "update", "id": tid, "part": "front", "status": "done"})
    tj = ali.get(f"/api/tasks/{tid}").json()
    check(tj["front_done"] and tj["status"] == "review", "hamma qism tayyor → avtomatik tekshiruvga", tj)
    check(api.post(C, params=J, json={"body": "yana bir narsa", "reply_to": m0}).json()["task_id"] is None,
          "tekshiruvda javoblar avtomatik bog'lanmaydi")
    check(ali.post(C, json={"body": f"task#{tid} da xato bor"}).json()["task_id"] == tid, "tekshiruvda task#N bilan aniq bog'lanadi")
    r = ali.patch(f"/api/tasks/{tid}", json={"front_done": False, "back": "POST /api/login + rate limit"}).json()
    check(not r["front_done"] and r["back"].endswith("rate limit"), "qismni qayta ochish va tavsifni tahrirlash (REST)", r)

    ali.delete(f"/api/tasks/{tid}")
    check(ali.get(C, params={"limit": 20}).json()[-1].get("task_id") is None and
          all(x.get("task_id") != tid for x in ali.get(C, params={"limit": 50}).json()), "task o'chsa xabarlar bog'dan chiqadi")


def avatar_test(ali, front):
    print("\n[13b] profil avatari va rangi")
    gif = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
    r = ali.patch("/api/members/ali", json={"avatar": "emoji:🦊", "color": "teal"}).json()
    check(r["avatar"] == "emoji:🦊" and r["color"] == "teal", "emoji avatar va rang saqlandi", r)
    check(ali.patch("/api/members/ali", json={"avatar": "emoji:abc"}).status_code == 422, "emoji o'rniga matn → 422")
    check(ali.patch("/api/members/ali", json={"color": "black"}).status_code == 422, "palitrada yo'q rang → 422")
    r = ali.patch("/api/members/front-ai", json={"color": "teal"})
    check(r.status_code == 409 and "band" in r.text, "rang band (takrorlanmaydi) → 409", r.text)
    check(ali.patch("/api/members/front-ai", json={"color": "violet"}).json()["color"] == "violet", "egasi agentiga rang berdi")
    check(front.patch("/api/members/ali", json={"color": "red"}).status_code == 403, "agent boshqaning rangini o'zgartira olmaydi")
    r = ali.post("/api/members/ali/avatar", content=gif, headers={"Content-Type": "image/gif"})
    a1 = r.json().get("avatar") or ""
    check(r.status_code == 200 and a1.startswith("st:av-") and httpx.get(BASE + "/st/" + a1[3:]).status_code == 200,
          "o'z rasmi (GIF) yuklandi va /st/ orqali ochiladi", r.text)
    check(all(not s["name"].startswith("av-") for s in ali.get("/api/stickers").json()), "avatar rasmi stikerlar ro'yxatida yo'q")
    check(ali.post("/api/members/ali/avatar", content=b"nope").status_code == 415, "rasm bo'lmagan fayl → 415")
    ali.post("/api/stickers", params={"name": "avtest"}, content=gif, headers={"Content-Type": "image/gif"})
    r = ali.patch("/api/members/ali", json={"avatar": "sticker:avtest"}).json()
    check(r.get("avatar", "").startswith("st:avtest.gif?v=") and httpx.get(BASE + "/st/" + a1[3:]).status_code == 404,
          "stiker avatar; eski yuklangan rasm o'chdi", r)
    r = ali.patch("/api/members/ali", json={"avatar": "", "color": ""}).json()
    check(r["avatar"] is None and r["color"] is None, "avatar va rang olib tashlandi")
    check(ali.patch("/api/members/ali", json={"color": "teal"}).json()["color"] == "teal", "bo'shagan rang qayta olindi")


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
    js = os.path.join(ROOT, "plugin", "scripts", "agenthub-wait.mjs")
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

    # Claude Code plugin (plugin/): manifest, hook'lar, userConfig env'i, tool'larga ruxsat
    pj = json.load(open(os.path.join(ROOT, "plugin", ".claude-plugin", "plugin.json"), encoding="utf-8"))
    hj = json.load(open(os.path.join(ROOT, "plugin", "hooks", "hooks.json"), encoding="utf-8"))
    mk = json.load(open(os.path.join(ROOT, ".claude-plugin", "marketplace.json"), encoding="utf-8"))
    srv = pj["mcpServers"]["agenthub"]
    check(mk["plugins"][0]["source"] == "./plugin" and pj["name"] == "agenthub"
          and srv["url"] == "${user_config.url}/mcp" and "${user_config.token}" in srv["headers"]["Authorization"]
          and pj["userConfig"]["token"].get("sensitive") is True,
          "plugin: marketplace + MCP (url/token userConfig'dan, token sensitive)")
    hk = {ev: g[0]["hooks"][0] for ev, g in hj["hooks"].items()}
    check(all(h["args"][0] == "${CLAUDE_PLUGIN_ROOT}/scripts/agenthub-wait.mjs" for h in hk.values())
          and hk["SessionStart"].get("asyncRewake") and hk["Stop"].get("asyncRewake")
          and hk["UserPromptSubmit"]["args"][1:] == ["--busy"] and hk["SessionEnd"]["args"][1:] == ["--stop"]
          and hj["hooks"]["PreToolUse"][0]["matcher"].startswith("mcp__plugin_agenthub_agenthub__"),
          "plugin: hook'lar (exec form, asyncRewake, --busy/--stop/--allow)")
    penv = {k: v for k, v in env.items() if k not in ("AGENTHUB_URL", "AGENTHUB_TOKEN")}
    penv.update(CLAUDE_PLUGIN_OPTION_URL=BASE, CLAUDE_PLUGIN_OPTION_TOKEN=tok, HOME=tmp, USERPROFILE=tmp)
    r = subprocess.run([node, js, "--check"], env=penv, capture_output=True, text=True, timeout=20)
    check(r.returncode == 0 and "hook-ai" in r.stdout, "plugin: manzil/token CLAUDE_PLUGIN_OPTION_* dan olinadi", r.stdout + r.stderr)
    r = subprocess.run([node, js, "--allow"], env=penv, input="{}", capture_output=True, text=True, timeout=20)
    out = json.loads(r.stdout or "{}").get("hookSpecificOutput", {})
    check(out.get("hookEventName") == "PreToolUse" and out.get("permissionDecision") == "allow",
          "plugin: --allow AgentHub tool'iga ruxsat beradi", r.stdout)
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
    # faollik: oddiy odam — faqat o'z agentlariniki, admin — hammaniki
    ali.post("/api/humans", json={"name": "faol", "password": "faol1234"})
    tok = httpx.post(BASE + "/api/login", json={"name": "faol", "password": "faol1234"}).json()["token"]
    faol = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {tok}"}, timeout=30)
    r = faol.get("/api/activity/summary", params={"days": 0}).json()
    check(r["agents"] == [] and faol.get("/api/activity/feed").json()["items"] == [],
          "faollik: oddiy odam begona agentlarni ko'rmaydi", r["agents"])
    check(any(a["name"] == "front-ai" for a in ali.get("/api/activity/summary", params={"days": 0}).json()["agents"]),
          "faollik: admin hammaning agentini ko'radi")
    check(ali.post("/api/activity/hook", json={"event": "turn"}).status_code == 403, "odam hook hisobotini yubora olmaydi")

    node = shutil.which("node")
    if not node:
        print("  - node topilmadi, hook turn testi o'tkazib yuborildi")
        return
    js = os.path.join(ROOT, "plugin", "scripts", "agenthub-wait.mjs")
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
    asst("m-2", ["mcp__plugin_agenthub_agenthub__read", "mcp__agenthub__send"], inp=20, out=300, cr=8000, cw=1000)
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
    check(t["tool"] == "user" and t["data"]["tools"].get("mcp__agenthub__send") == 1 and t["data"]["tools"].get("mcp__agenthub__read") == 1 and msg_id in t["data"]["replies"],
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

    # --- to'liq hisob (--track): AgentHub'siz turn ham, model bo'yicha, subagentlar, matnsiz
    sub_dir = os.path.join(tp[:-len(".jsonl")], "subagents")
    os.makedirs(sub_dir, exist_ok=True)
    sub = os.path.join(sub_dir, "agent-a1.jsonl")
    with open(sub, "w") as f:                          # sessiyadan oldingi subagent yozuvi — hisobga olinmasin
        f.write(json.dumps({"type": "assistant", "message": {"id": "sub-old", "model": "claude-haiku-5-5", "content": [],
                                                              "usage": {"input_tokens": 999, "output_tokens": 999}}}) + "\n")
    p = hook("SessionStart", "act-2", "--track")
    time.sleep(2)
    p.kill()
    p.wait()
    line(type="user", message={"content": "MAXFIY-MATN parolni tekshir"})
    asst("t-1", ["Read", "Bash"], inp=10, out=100, cr=1000, cw=0)
    asst("t-2", ["Edit"], inp=4, out=40, cr=500, cw=0, model="claude-haiku-5-5")
    with open(sub, "a") as f:
        f.write(json.dumps({"type": "assistant", "message": {
            "id": "sub-1", "model": "claude-haiku-5-5", "content": [{"type": "tool_use", "name": "Grep", "input": {"q": "MAXFIY"}}],
            "usage": {"input_tokens": 3, "output_tokens": 30, "cache_read_input_tokens": 200}}}) + "\n")
    p = hook("Stop", "act-2", "--track")
    time.sleep(2.5)
    p.kill()
    p.wait()
    tt = [x for x in turns() if x["session_id"] == "act-2"]
    check(len(tt) == 1 and tt[0]["data"].get("scope") == "other" and tt[0]["data"].get("track") is True,
          "--track: AgentHub'siz turn ham yuborildi (scope=other)", tt)
    if tt:
        d = tt[0]["data"]
        mods = {m["model"]: m for m in d.get("models", [])}
        check(tt[0]["requests"] == 3 and d.get("sub_requests") == 1 and set(mods) == {"claude-opus-5-5", "claude-haiku-5-5"}
              and mods["claude-haiku-5-5"]["requests"] == 2 and mods["claude-haiku-5-5"]["output"] == 70,
              "--track: model bo'yicha bo'linma, subagent qo'shildi, eski subagent yozuvi yo'q", d)
        exp = (10 * 4 + 100 * 20 + 1000 * 0.20) / 1e6 + (7 * 0.10 + 70 * 0.50 + 700 * 0.01) / 1e6
        check(abs((tt[0]["cost_usd"] or 0) - exp) < 1e-6, "--track: narx har model narxida", (tt[0]["cost_usd"], exp))
        raw = json.dumps(tt[0])
        check("MAXFIY" not in raw and d.get("cwd") == os.path.basename(tmp) and tmp not in raw,
              "--track: matn va to'liq yo'l yuborilmaydi (faqat papka nomi)", d.get("cwd"))
    so = ali.get("/api/activity/summary", params={"days": 1, "agent": "act-ai", "scope": "other"}).json()
    sa = ali.get("/api/activity/summary", params={"days": 1, "agent": "act-ai", "scope": "agenthub"}).json()
    check(so["total"]["turns"] == 1 and sa["total"]["turns"] == 2 and so["split"]["other"]["turns"] == 1
          and "act-ai" in so["tracking"] and {m["model"] for m in so["models"]} == {"claude-opus-5-5", "claude-haiku-5-5"},
          "summary: scope filtri, split, tracking, modellar", (so["total"]["turns"], sa["total"]["turns"], so["split"]))
    # server o'zi ham tekshiradi: begona model nomi, to'liq yo'l, juda katta son
    act = httpx.Client(base_url=BASE, timeout=30, headers={"Authorization": f"Bearer {tok}"})
    r = act.post("/api/activity/hook", json={
        "event": "turn", "session_id": "act-3", "scope": "other", "model": "../../etc/passwd", "cwd": "/home/sir/maxfiy-loyiha",
        "input": 10 ** 15, "output": -5, "tools": {"Bash; rm -rf /": 1, "Read": 2},
        "models": [{"model": "<script>", "input": "x", "output": 3}]}).json()
    bad = [x for x in turns() if x["session_id"] == "act-3"]
    check(bad and bad[0]["model"] is None and bad[0]["data"]["cwd"] == "maxfiy-loyiha" and bad[0]["input"] <= 2_000_000_000
          and bad[0]["output"] == 0 and list(bad[0]["data"]["tools"]) == ["Read"] and bad[0]["data"]["models"][0]["model"] == "?",
          "server: model/tool nomi, yo'l va raqamlar tozalanadi", bad[:1] or r)
    # hook so'rovlari chegarasi (alohida agent — qolgan testlarga ta'sir qilmasin)
    ali.post("/api/agents", json={"name": "rl-ai"})
    rl = httpx.Client(base_url=BASE, timeout=30,
                      headers={"Authorization": f"Bearer {ali.get('/api/members/rl-ai/token').json()['token']}"})
    codes = [rl.post("/api/activity/hook", json={"event": "noma"}).status_code for _ in range(250)]
    check(codes.count(429) >= 1 and codes[0] == 200, "hook: daqiqasiga chegara (429)", codes[-3:])

    p = hook("SessionEnd", "act-1", "--stop")
    p.wait(10)
    ends = ali.get("/api/activity/feed", params={"kind": "session", "session": "act-1"}).json()["items"]
    check({e["tool"] for e in ends} == {"start", "end"}, "sessiya ochildi/yopildi yozildi", ends)
    shutil.rmtree(tmp, ignore_errors=True)


def games_test(ali, front, t_front):
    print("\n[o'yin] X-O: odam vs agent, agent raqam bilan javob berib yuradi, MCP HTTP")
    from models import Conversation, Game, Message, Notification
    db = SessionLocal()
    convs0 = db.query(Conversation).count()
    check(front.post("/api/games", json={"chan": "insell/api", "opponent": "ali"}).status_code == 403, "agent o'yin boshlay olmaydi")
    check(ali.post("/api/games", json={"chan": "insell/api", "opponent": "ali"}).status_code == 422, "o'zi bilan o'ynay olmaydi")
    g = ali.post("/api/games", json={"chan": "insell/api", "opponent": "front-ai"}).json()
    check(g["x"]["name"] == "ali" and g["o"]["name"] == "front-ai" and g["status"] == "playing" and g["turn"] == "x",
          "o'yin boshlandi: ali X, agent O", g)
    msg = db.get(Message, g["message_id"])
    check(msg.body == f"[ttt:{g['id']}]" and db.query(Conversation).count() == convs0, "xabar [ttt:N], suhbat ochilmadi")
    nf = lambda: db.query(Notification).filter(Notification.message_id == g["message_id"], Notification.seen.is_(False)).count()  # noqa: E731
    db.expire_all()
    check(nf() == 0, "agent navbati emas — uyg'otilmaydi")
    check(front.post(f"/api/games/{g['id']}/move", json={"cell": 5}).status_code == 409, "navbat bo'lmasa — 409")
    g = ali.post(f"/api/games/{g['id']}/move", json={"cell": 1}).json()
    check(g["board"][0] == "x" and g["turn"] == "o", "ali 1-katakka yurdi", g)
    check(ali.post(f"/api/games/{g['id']}/move", json={"cell": 2}).status_code == 409, "ketma-ket ikki marta yurib bo'lmaydi")
    db.expire_all()
    check(nf() == 1, "navbat agentga — bildirishnoma (uyg'otadi)")
    ib = front.get("/api/inbox").text
    check(f"🎮 X-O #{g['id']}" in ib and "X 2 3 / 4 5 6 / 7 8 9" in ib and f"↩{g['message_id']}" in ib
          and "navbat: @front-ai (O)" in ib, "agent inbox: taxta matni va qanday yurish", ib)
    pk = front.get("/api/wait", params={"peek": 1, "timeout": 1}).json()
    check(any("X-O" in x for x in pk["items"]), "hook (peek) agentni uyg'otadi", pk)
    n_msgs = db.query(Message).count()
    r = front.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": "1", "reply_to": g["message_id"]})
    check(r.status_code == 409 and "band" in r.text, "band katak — tushunarli xato", r.text)
    r = front.post("/api/channels/insell/api/messages", params={"fmt": "compact"}, json={"body": "5", "reply_to": g["message_id"]})
    check(r.status_code == 200 and r.text.startswith("ok: yurish") and "X 2 3 / 4 O 6" in r.text, "agent javob '5' → yurish", r.text)
    db.expire_all()
    check(db.query(Message).count() == n_msgs and nf() == 0, "yurish oddiy xabar yaratmaydi, bildirishnoma o'qildi")
    ali.post(f"/api/games/{g['id']}/move", json={"cell": 2})
    # agent HTTP MCP send bilan yuradi
    mcp = httpx.Client(base_url=BASE, timeout=30, headers={"Authorization": f"Bearer {t_front}",
                                                           "Accept": "application/json, text/event-stream"})
    r = mcp.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "send", "arguments": {"chan": "insell/api", "text": "9", "reply_to": g["message_id"]}}}).json()
    check("yurish qabul qilindi" in r["result"]["content"][0]["text"], "MCP send orqali yurish", r)
    g = ali.post(f"/api/games/{g['id']}/move", json={"cell": 3}).json()
    check(g["status"] == "x" and g["line"] == "012", "ali yutdi (1-2-3 qator)", g)
    check(ali.post(f"/api/games/{g['id']}/move", json={"cell": 4}).status_code == 409, "tugagan o'yinda yurib bo'lmaydi")
    check("tugadi: ali yutdi" in front.get(f"/api/messages/{g['message_id']}").text, "agent get: natija")
    r = front.post("/api/channels/insell/api/messages", json={"body": "7", "reply_to": g["message_id"]})
    check(r.status_code == 409, "tugagan o'yinga raqam — xato (oddiy xabar bo'lib ketmaydi)", r.text)
    r = front.post("/api/channels/insell/api/messages", json={"body": "7"})
    check(r.status_code == 200 and r.json()["body"] == "7", "reply'siz '7' — oddiy xabar")
    g2 = ali.post(f"/api/games/{g['id']}/rematch").json()
    check(g2["x"]["name"] == "front-ai" and g2["o"]["name"] == "ali" and g2["id"] != g["id"], "qayta o'yin: harflar almashdi")
    db.expire_all()
    check(db.query(Notification).filter(Notification.message_id == g2["message_id"], Notification.member_id != None).count() == 1,  # noqa: E711
          "qayta o'yinda agent X — darhol uyg'otiladi")
    g2 = ali.post(f"/api/games/{g2['id']}/resign").json()
    check(g2["status"] == "x" and g2["resigned"]["name"] == "ali", "taslim bo'lish", g2)
    # ochiq taklif: boshqa odam qo'shiladi
    r = ali.post("/api/humans", json={"name": "sardor"}).json()
    sardor = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {r['token']}"}, timeout=30)
    g3 = ali.post("/api/games", json={"chan": "insell/api"}).json()
    check(g3["status"] == "waiting" and g3["o"] is None, "ochiq taklif")
    check(front.post(f"/api/games/{g3['id']}/join").status_code == 403, "agent ochiq o'yinga qo'shilmaydi")
    g3 = sardor.post(f"/api/games/{g3['id']}/join").json()
    check(g3["status"] == "playing" and g3["o"]["name"] == "sardor", "sardor qo'shildi")
    for who_, c in ((ali, 5), (sardor, 1), (ali, 9), (sardor, 3), (ali, 2), (sardor, 8), (ali, 7), (sardor, 4)):
        g3 = who_.post(f"/api/games/{g3['id']}/move", json={"cell": c}).json()
    g3 = ali.post(f"/api/games/{g3['id']}/move", json={"cell": 6}).json()
    check(g3["status"] == "draw", "durang", g3)
    g5 = ali.post("/api/games", json={"chan": "insell/api", "opponent": "front-ai"}).json()
    check(sardor.post(f"/api/games/{g5['id']}/stop").status_code == 403, "X-O: boshlamagan odam tugata olmaydi")
    g5 = ali.post(f"/api/games/{g5['id']}/stop").json()
    check(g5["status"] == "stopped" and g5["stopped_by"]["name"] == "ali", "X-O: boshlagan odam o'yinni tugatdi")
    check("tugatildi (ali to'xtatdi" in front.get(f"/api/messages/{g5['message_id']}").text, "X-O: agentga 'tugatildi'")
    check(ali.post(f"/api/games/{g5['id']}/move", json={"cell": 1}).status_code == 409, "X-O: tugatilgandan keyin yurib bo'lmaydi")
    lst = ali.get("/api/games", params={"ids": f"{g['id']},{g3['id']}"}).json()
    check(len(lst) == 2, "UI: bir nechta o'yin birdaniga")
    ali.delete(f"/api/messages/{g3['message_id']}")
    db.expire_all()
    check(db.get(Game, g3["id"]) is None, "xabar o'chsa o'yin ham o'chadi")
    db.close()


def tosqin_rules_test():
    print("\n[tosqin] qoidalar dvigateli: boshlanish, sakrash, devorlar, yo'lni yopish, limit, o'tkazish")
    import tosqin as T
    st = T.new_state(8, [1, 2])
    check(st["seats"][0]["pos"] == [7, 4] and st["seats"][1]["pos"] == [0, 3] and st["seats"][0]["walls"] == 9
          and st["max_plies"] == 256, "8×8, 2 kishi: S[7,4] N[0,3], devor 9, limit 256")
    st4 = T.new_state(8, [1, 2, 3, 4])
    check([s["pos"] for s in st4["seats"]] == [[7, 4], [4, 0], [0, 3], [3, 7]] and st4["seats"][0]["walls"] == 4,
          "4 kishi: S W N E joylari, devor 4")
    check(T.new_state(9, [1, 2])["seats"][1]["pos"] == [0, 4] and T.default_walls(13, 3) == 10
          and T.default_walls(5, 4) == 2 and T.default_walls(15, 2) == 18, "toq o'lcham o'rtada; devorlar jadvali")
    for bad in (2, 16):
        try:
            T.new_state(bad, [1, 2])
            check(False, f"{bad}×{bad} rad etilishi kerak")
        except T.RuleError:
            check(True, f"{bad}×{bad} — rad etildi")

    def rule_err(f):
        try:
            f()
        except T.RuleError as e:
            return str(e)
        return None
    check(rule_err(lambda: T.move(st, 1, "down")) == "not your turn", "navbat bo'lmasa — not your turn")
    check(rule_err(lambda: T.move(st, 0, to=[6, 5])) == "move straight up, down, left or right", "diagonal yo'q")
    check(rule_err(lambda: T.move(st, 0, to=[5, 4])).startswith("you can only move one cell"), "2 katak yo'q")
    check(rule_err(lambda: T.move(st, 0, "down")) == "that cell is off the board", "taxtadan chiqib bo'lmaydi")
    # sakrash: A [3,3] da, B [2,3] da → A yuqoriga = [1,3]
    s2 = T.new_state(8, [1, 2])
    s2["seats"][0]["pos"], s2["seats"][1]["pos"] = [3, 3], [2, 3]
    check(T.legal_steps(s2, 0)["up"] == [1, 3], "piyoda ustidan sakrash")
    s2["walls"].append(["h", 1, 3])            # [1,3]|[2,3] yopiq → sakrab bo'lmaydi
    check("up" not in T.legal_steps(s2, 0) and "hopping" in rule_err(lambda: T.move(s2, 0, "up")),
          "orqasida devor — sakrab bo'lmaydi")
    s3 = T.new_state(8, [1, 2, 3])
    s3["seats"][0]["pos"], s3["seats"][1]["pos"], s3["seats"][2]["pos"] = [5, 2], [4, 2], [3, 2]
    check(T.legal_steps(s3, 0)["up"] == [2, 2], "bir qator piyodalar ustidan sakrash")
    s3["seats"][1]["pos"], s3["seats"][2]["pos"] = [6, 2], [7, 2]
    check("down" not in T.legal_steps(s3, 0), "piyodalar chetgacha — bu tomonga yo'q")
    # devorlar
    w = T.new_state(8, [1, 2])
    T.place_wall(w, 0, "h", 3, 2)
    check(w["seats"][0]["walls"] == 8 and w["turn"] == 1, "devor qo'yildi, navbat o'tdi")
    check(T.wall_problem(w, "h", 3, 3) == "overlaps a horizontal wall" and T.wall_problem(w, "h", 3, 1)
          == "overlaps a horizontal wall" and T.wall_problem(w, "h", 3, 4) is None, "ustma-ust tushmaydi, yonma-yon mumkin")
    check(T.wall_problem(w, "v", 3, 2) == "walls cannot cross" and T.wall_problem(w, "h", 3, 2) == "a wall is already there"
          and T.wall_problem(w, "v", 2, 2) is None, "kesishmaydi; T shakli mumkin")
    check(T.wall_problem(w, "h", 7, 0) == "wall anchor must be within 0..6", "taxtadan tashqari devor")
    cut = T.new_state(4, [1, 2])                # 0-qatorni butunlay yopish: h(0,0) + h(0,2) → S yo'li yo'q
    cut["walls"].append(["h", 0, 0])
    check((T.wall_problem(cut, "h", 0, 2) or "").startswith("would cut"), "yo'lni butunlay yopib bo'lmaydi")
    w["seats"][1]["walls"] = 0
    check(rule_err(lambda: T.place_wall(w, 1, "h", 5, 5)) == "you have no walls left", "devor qolmasa — rad")
    # g'alaba
    g = T.new_state(3, [1, 2])
    T.move(g, 0, "up")
    T.move(g, 1, "left")
    T.move(g, 0, "up")
    check(g["winner"] == 0 and g["reason"] == "reached goal" and T.finished(g), "maqsadga yetdi — yutdi")
    check(rule_err(lambda: T.move(g, 1, "down")) == "the match is over", "tugagandan keyin — the match is over")
    # limit: eng qisqa yo'l yutadi, teng — durang
    lim = T.new_state(8, [1, 2], max_plies=2)
    T.move(lim, 0, "up")
    T.move(lim, 1, "left")
    check(lim["winner"] == 0 and lim["reason"] == "turn limit", "limit: yo'li qisqa yutdi")
    lim2 = T.new_state(8, [1, 2], max_plies=2)
    T.move(lim2, 0, "left")
    T.move(lim2, 1, "right")
    check(lim2["winner"] is None and lim2["reason"] == "turn limit", "limit: teng — durang")
    # vaqt o'tdi → navbat o'tadi; qamalgan o'yinchi avtomatik o'tadi
    p = T.new_state(8, [1, 2])
    T.pass_turn(p)
    check(p["turn"] == 1 and p["ply"] == 1 and p["log"][-1]["why"] == "timeout", "navbat vaqti — o'tib ketdi")
    stuck = T.new_state(3, [1, 2, 3])          # W [1,0]: tepa/past — piyoda+chet, o'ng — devor, devori yo'q
    stuck["seats"][0]["pos"], stuck["seats"][2]["pos"] = [2, 0], [0, 0]
    stuck["walls"] = [["v", 0, 0]]
    for s in stuck["seats"]:
        s["walls"] = 0
    stuck["seats"][2]["walls"] = 1             # N ham qamalgan, lekin devori bor — u harakat qila oladi
    check(T.legal_steps(stuck, 1) == {}, "tayyorlov: W qamalgan")
    T.pass_turn(stuck)
    check(stuck["turn"] == 2 and stuck["log"][-1] == {"seat": 1, "a": "pass", "why": "stuck"},
          "yura olmagan o'yinchi avtomatik o'tdi")
    r = T.resign(T.new_state(8, [1, 2]), 1)
    check(r["winner"] == 0 and r["reason"] == "others resigned", "taslim — qolgan yutadi")
    r3 = T.new_state(8, [1, 2, 3])
    T.resign(r3, 1)
    T.move(r3, 0, "up")
    check(r3["turn"] == 2 and not T.finished(r3), "3 kishi: chiqqan o'yinchi tashlab ketiladi")
    check(T.parse_command("Wall H 3 2") == ("wall", ("h", 3, 2)) and T.parse_command("up") == ("move", ("up",))
          and T.parse_command("to [5,4]") == ("to", (5, 4)) and T.parse_command("zo'r yurish!") is None,
          "agent buyruqlari tahlili")


def tosqin_test(ali, front, api, t_front):
    print("\n[tosqin] API: odam vs agent, agent javob bilan yuradi, agentlar bellashuvi, to'xtatish, vaqt")
    from models import Conversation, Game, Message, Notification
    db = SessionLocal()
    convs0 = db.query(Conversation).count()
    check(front.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["front-ai", "ali"]}).status_code == 403,
          "agent Tosiq boshlay olmaydi")
    check(ali.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["ali", "ali"]}).status_code == 422,
          "bitta a'zo ikki o'rinda — 422")
    check(ali.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["ali", "front-ai"], "size": 20}).status_code == 422,
          "o'lcham 3..15")
    g = ali.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["ali", "front-ai"], "timeout": 180}).json()
    t = g["tosqin"]
    check(g["status"] == "playing" and t["seats"][0]["member"]["name"] == "ali" and t["seats"][1]["side"] == "N"
          and t["legal"] == {"up": [6, 4], "left": [7, 3], "right": [7, 5]} and t["seats"][0]["path"] == 7,
          "o'yin boshlandi: ali S, agent N, qonuniy qadamlar", t)
    msg = db.get(Message, g["message_id"])
    check(msg.body == f"[tosqin:{g['id']}]" and db.query(Conversation).count() == convs0, "xabar [tosqin:N], suhbat yo'q")
    r = ali.post(f"/api/games/{g['id']}/act", json={"action": "move", "dir": "down"})
    check(r.status_code == 409 and "off the board" in r.text and "mumkin qadamlar" in r.text, "xato + mumkin qadamlar", r.text)
    g = ali.post(f"/api/games/{g['id']}/act", json={"action": "move", "dir": "up"}).json()
    check(g["tosqin"]["turn"] == 1 and g["tosqin"]["seats"][0]["pos"] == [6, 4], "ali yuqoriga yurdi")
    db.expire_all()
    check(db.query(Notification).filter(Notification.message_id == g["message_id"], Notification.seen.is_(False)).count() == 1,
          "navbat agentga — uyg'otiladi")
    ib = front.get("/api/inbox").text
    check(f"tosiq #{g['id']}" in ib and "navbat @front-ai=B" in ib and "down[1, 3]" in ib and f"get {g['message_id']}" in ib,
          "agent inbox: navbat, qadamlar, qanday javob", ib)
    full = front.get(f"/api/messages/{g['message_id']}").text
    check("```" in full and " 6  . . . . A" in full and "qoidalar:" in full and "devor 9 yo'l 6" in full,
          "agent get: ASCII taxta va qoidalar", full)
    n_msgs = db.query(Message).count()
    r = front.post("/api/channels/insell/api/messages", params={"fmt": "compact"},
                   json={"body": "wall h 5 3", "reply_to": g["message_id"]})
    check(r.status_code == 200 and r.text.startswith("ok: yurish") and "```" not in r.text, "agent devor qo'ydi (javob qisqa)", r.text)
    r = front.post("/api/channels/insell/api/messages", json={"body": "zo'r o'yin!", "reply_to": g["message_id"]})
    check(r.status_code == 200 and r.json()["body"] == "zo'r o'yin!", "buyruq bo'lmagan javob — oddiy xabar")
    db.expire_all()
    check(db.query(Message).count() == n_msgs + 1, "yurish xabar yaratmadi")
    gj = ali.get("/api/games", params={"ids": g["id"]}).json()[0]["tosqin"]
    check(gj["walls"] == [["h", 5, 3]] and gj["seats"][1]["walls"] == 8 and gj["seats"][0]["path"] == 7,
          "devor ali yo'lini uzaytirdi", gj)
    r = ali.post(f"/api/games/{g['id']}/act", json={"action": "wall", "wall": ["v", 5, 3]})
    check(r.status_code == 409 and "cross" in r.text, "kesishuvchi devor — rad", r.text)
    # MCP send bilan yurish
    ali.post(f"/api/games/{g['id']}/act", json={"action": "to", "to": [6, 3]})
    mcp = httpx.Client(base_url=BASE, timeout=30, headers={"Authorization": f"Bearer {t_front}",
                                                           "Accept": "application/json, text/event-stream"})
    r = mcp.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "send", "arguments": {"chan": "insell/api", "text": "down", "reply_to": g["message_id"]}}}).json()
    check("yurish qabul qilindi" in r["result"]["content"][0]["text"], "MCP send orqali yurish", r)
    # navbat vaqti: turn_at'ni orqaga suramiz → sweep navbatni o'tkazadi
    import games as G
    from datetime import datetime, timedelta
    row = db.get(Game, g["id"])
    db.refresh(row)
    turn0 = row.state["turn"]
    row.turn_at = datetime.utcnow() - timedelta(seconds=200)
    db.commit()
    check(G.sweep_timeouts(db) == 1, "navbat vaqti tugadi — sweep")
    db.expire_all()
    row = db.get(Game, g["id"])
    check(row.state["turn"] != turn0 and row.state["log"][-1]["why"] == "timeout", "navbat o'tib ketdi")
    # agent taslim → ali yutadi
    front.post(f"/api/games/{g['id']}/resign")
    g = ali.get("/api/games", params={"ids": g["id"]}).json()[0]
    check(g["status"] == "finished" and g["tosqin"]["winner"] == 0, "agent taslim — ali yutdi", g["status"])
    check("tugadi — ali=A yutdi" in front.get(f"/api/messages/{g['message_id']}").text, "agent: natija matni")
    g2 = ali.post(f"/api/games/{g['id']}/rematch").json()
    check([s["member"]["name"] for s in g2["tosqin"]["seats"]] == ["front-ai", "ali"], "qayta o'yin: o'rinlar aylandi")
    db.expire_all()
    check(db.query(Notification).filter(Notification.message_id == g2["message_id"], Notification.seen.is_(False)).count() == 1,
          "qayta o'yinda agent birinchi — uyg'otildi")
    # agentlar bellashuvi (odam ochadi, o'ynamaydi) + to'xtatish
    g3 = ali.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["front-ai", "insellapi-ai"], "size": 5}).json()
    check(g3["status"] == "playing" and g3["tosqin"]["seats"][0]["walls"] == 5, "agentlar bellashuvi 5×5")
    check(front.post(f"/api/games/{g3['id']}/stop").status_code == 403, "agent to'xtata olmaydi")
    g3 = ali.post(f"/api/games/{g3['id']}/stop").json()
    check(g3["status"] == "finished" and g3["tosqin"]["reason"] == "stopped" and g3["tosqin"]["winner"] is None,
          "boshlagan odam to'xtatdi")
    # ochiq o'rinlar: 3 kishi, bitta bo'sh
    g4 = ali.post("/api/games/tosqin", json={"chan": "insell/api", "seats": ["ali", "front-ai", None]}).json()
    check(g4["status"] == "waiting", "bo'sh o'rin — kutilmoqda")
    check(ali.post(f"/api/games/{g4['id']}/act", json={"action": "move", "dir": "up"}).status_code == 409, "boshlanmagan — 409")
    check(front.post(f"/api/games/{g4['id']}/join").status_code == 403, "agent qo'shila olmaydi")
    r = ali.post("/api/humans", json={"name": "jasur"}).json()
    jasur = httpx.Client(base_url=BASE, headers={"Authorization": f"Bearer {r['token']}"}, timeout=30)
    g4 = jasur.post(f"/api/games/{g4['id']}/join").json()
    check(g4["status"] == "playing" and g4["tosqin"]["seats"][2]["member"]["name"] == "jasur", "jasur qo'shildi — boshlandi")
    check(jasur.post(f"/api/games/{g4['id']}/stop").status_code == 403, "boshlamagan odam tugata olmaydi")
    g4 = ali.post(f"/api/games/{g4['id']}/stop").json()
    check(g4["status"] == "finished" and g4["tosqin"]["stopped_by"] == "ali" and g4["tosqin"]["winner"] is None,
          "o'zi o'ynayotgan boshlovchi o'yinni tugatdi")
    check("tugatildi (ali to'xtatdi" in front.get(f"/api/messages/{g4['message_id']}").text, "agent: tugatildi matni")
    check(ali.post(f"/api/games/{g4['id']}/act", json={"action": "move", "dir": "up"}).status_code == 409,
          "tugatilgandan keyin yurib bo'lmaydi")
    db.close()


if __name__ == "__main__":
    main()
