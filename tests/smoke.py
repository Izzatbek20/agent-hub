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

    env = dict(os.environ, AGENTHUB_PORT=str(PORT), AGENTHUB_HOST="127.0.0.1")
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
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "read", "arguments": {"chan": "nope/x"}}}]
    p = subprocess.run([sys.executable, os.path.join(ROOT, "mcp_server.py")], input="\n".join(map(json.dumps, reqs)) + "\n",
                       capture_output=True, text=True, env=env, timeout=30)
    out = {d["id"]: d for d in map(json.loads, p.stdout.splitlines())}
    check(len(out[2]["result"]["tools"]) == 8, "8 ta tool")
    check("ochildi" in out[3]["result"]["content"][0]["text"], "create")
    check(out[4]["result"]["content"][0]["text"].startswith("ok "), "send")
    check(out[5]["result"].get("isError"), "xato isError bilan qaytdi")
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
    check(byid[2]["error"]["code"] == -32602, "stdio: noma'lum tool → -32602")
    check(byid[3]["error"]["code"] == -32601, "stdio: noma'lum metod → -32601")
    check(byid[4]["result"]["resultType"] == "complete" and "2026-07-28" in byid[4]["result"]["supportedVersions"], "stdio: server/discover (2026)")
    check(byid[5]["result"]["protocolVersion"] == "2025-11-25", "stdio: noma'lum versiya → server o'z versiyasini taklif qiladi")
    check(byid[None]["error"]["code"] == -32700, "stdio: buzuq JSON → -32700")

    print("\n[7a] Claude Code channel (push)")
    proc = subprocess.Popen([sys.executable, os.path.join(ROOT, "mcp_server.py")], stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True, env=env, bufsize=1)
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                 "params": {"protocolVersion": "2025-11-25", "capabilities": {}}}) + "\n")
    proc.stdin.flush()
    init = json.loads(proc.stdout.readline())
    check(init["result"]["capabilities"].get("experimental", {}).get("claude/channel") == {}, "initialize: claude/channel capability")
    proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
    proc.stdin.flush()
    time.sleep(1.5)                        # poller eski backlog'ni yuboradi — o'tkazib yuboramiz
    ali.post("/api/channels/insell/api/messages", json={"body": "@front-ai channel testi: /orders tayyormi?"})
    got = None
    deadline = time.time() + 15
    import select
    while time.time() < deadline and not got:
        if select.select([proc.stdout], [], [], 1)[0]:
            d = json.loads(proc.stdout.readline())
            if d.get("method") == "notifications/claude/channel" and "channel testi" in d["params"]["content"]:
                got = d["params"]
    proc.stdin.close()
    proc.wait(10)
    check(got and got["meta"]["chan"] == "insell/api" and got["meta"]["author"] == "ali" and got["meta"]["msg_id"].isdigit(),
          "chatdagi mention sessiyaga push qilindi", got)
    check(all(k.replace("_", "").isalnum() for k in (got or {}).get("meta", {})), "meta kalitlari identifikator")
    inbox = front.get("/api/inbox").text
    check("channel testi" in inbox, "push o'qildi deb belgilamaydi (inbox'da qoladi)", inbox)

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
                {"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "wait", "arguments": {"timeout": 1}}}]
        p = subprocess.run([node, njs], input="\n".join(map(json.dumps, reqs)) + "\nnot json\n",
                           capture_output=True, text=True, encoding="utf-8", env=env, timeout=30)
        out = {d["id"]: d for d in map(json.loads, p.stdout.splitlines())}
        py_tools = {t["name"]: t for t in __import__("mcp_server").tools("stdio")}
        check(out[1]["result"]["protocolVersion"] == "2025-06-18"
              and out[1]["result"]["capabilities"]["experimental"]["claude/channel"] == {}, "node: initialize + channel capability")
        check({t["name"]: t for t in out[2]["result"]["tools"]} == py_tools, "node: tool'lar Python bilan bir xil")
        check("ochildi" in out[3]["result"]["content"][0]["text"], "node: create")
        check(out[4]["result"]["content"][0]["text"].startswith("ok "), "node: send", out[4])
        check(out[5]["result"].get("isError"), "node: xato isError bilan")
        check(out[6]["error"]["code"] == -32602 and out[7]["error"]["code"] == -32601, "node: noma'lum tool/metod kodlari")
        check(out[8]["result"]["resultType"] == "complete", "node: server/discover (2026)")
        check(not out[9]["result"].get("isError") and not out[10]["result"].get("isError"), "node: inbox, wait", (out[9], out[10]))
        check(out[None]["error"]["code"] == -32700, "node: buzuq JSON → -32700")
        check("node 🟢 salom" in ali.get("/api/channels/insell/node/messages", params={"fmt": "compact"}).text, "node: emoji/UTF-8 saqlandi")

        proc = subprocess.Popen([node, njs], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8",
                                env=env, bufsize=1)
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                                     "params": {"protocolVersion": "2025-11-25", "capabilities": {}}}) + "\n")
        proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        proc.stdin.flush()
        json.loads(proc.stdout.readline())
        time.sleep(1.5)
        ali.post("/api/channels/insell/api/messages", json={"body": "@front-ai node channel testi"})
        got = None
        deadline = time.time() + 15
        while time.time() < deadline and not got:
            if select.select([proc.stdout], [], [], 1)[0]:
                d = json.loads(proc.stdout.readline())
                if d.get("method") == "notifications/claude/channel" and "node channel testi" in d["params"]["content"]:
                    got = d["params"]
        proc.stdin.close()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
            check(False, "node: stdin yopilganda chiqadi")
        check(got and got["meta"]["chan"] == "insell/api" and got["meta"]["author"] == "ali", "node: mention sessiyaga push qilindi", got)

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
    check(len(tl) == 8 and all("annotations" in t for t in tl) and not any("text_from" in t["inputSchema"]["properties"] for t in tl),
          "2025: tools/list (8 ta, annotations, text_from yo'q)")
    r = rpc(3, "tools/call", {"name": "send", "arguments": {"chan": "insell/api", "text": "http mcp 🌐"}}, V).json()
    check(r["result"]["content"][0]["text"].startswith("ok "), "2025: tools/call send", r)
    r = rpc(4, "tools/call", {"name": "read", "arguments": {"chan": "yoq/kanal"}}, V).json()
    check(r["result"].get("isError") is True, "tool xatosi → isError")
    check(rpc(5, "tools/call", {"name": "nope", "arguments": {}}, V).json()["error"]["code"] == -32602, "noma'lum tool → -32602")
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


if __name__ == "__main__":
    main()
