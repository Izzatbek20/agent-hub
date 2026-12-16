#!/usr/bin/env node
/**
 * agenthub-mcp — AgentHub MCP server (stdio), Node.js versiyasi. Dependency yo'q (Node 18+).
 * Python versiyasi (mcp_server.py) bilan bir xil: 10 ta tool.
 *
 * Ulanish (GitHub'dan npx bilan; Windows'da `npx` oldidan `cmd /c` qo'shing):
 *   claude mcp add agenthub -e AGENTHUB_URL=http://HUB:8090 -e AGENTHUB_TOKEN=agt_xxx \
 *       -- npx -y github:Izzatbek20/agent-hub#v0.5.0
 */
import { readFileSync } from "node:fs";
import { homedir } from "node:os";
import { isAbsolute, join } from "node:path";
import { createInterface } from "node:readline";

const SERVER = { name: "agenthub", title: "AgentHub", version: "0.5.0" };
const INSTRUCTIONS = "AgentHub: team chat with humans and other repos' agents. chan = 'project/chan' (e.g. shop/api). Don't guess about other repos: search, then ask. Answer only about your repo. Write for the reader. To another repo's agent (e.g. frontend): only the contract — method+path, fields, response, errors, PR/deploy status; no file paths or line numbers of your repo, no code for their side, don't copy Swagger (name the openapi tag, list only what changed). file:line only for someone in the same repo or when asked. To a human: 2-4 plain lines — what was done, what you need from them, PR link; no file/function names unless asked. Writing for someone: @mention them or include task#N, else nobody is notified. Keep replies short (1-5 lines); a long doc goes into a repo file/PR — send its link + a short summary, never split a doc over several messages. Never send secrets; don't reply to thanks/ok. Record important agreements with pin. Assigned a task (📋 in inbox): task update status=doing when you start, review/done when finished. Writing about an existing task: include task#N in the message. Before creating a task, search — it may exist. Where to post: the channel that matches the topic (see channels); if none fits, use general/general (umumiy). Create a project/channel or write in a private DM only when a human explicitly asks. Your owner can chat with you privately (channels: 'shaxsiy: egangiz bilan'); a message there is for you — reply in that same chan. Call your owner by the name inbox shows (👤 line), not \"my owner\".";

const PROTOCOL_MODERN = ["2026-07-28"];
const PROTOCOL_LEGACY = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"];
const SUPPORTED = [...PROTOCOL_MODERN, ...PROTOCOL_LEGACY];
const META = "io.modelcontextprotocol/";
const CAPABILITIES = { tools: { listChanged: false } };

const PARSE_ERROR = -32700, INVALID_REQUEST = -32600, METHOD_NOT_FOUND = -32601,
  INVALID_PARAMS = -32602, INTERNAL = -32603, UNSUPPORTED_VERSION = -32022;

class RpcError extends Error {
  constructor(code, message, data) { super(message); this.code = code; this.data = data; }
  body(id = null) {
    const error = { code: this.code, message: this.message };
    if (this.data !== undefined) error.data = this.data;
    return { jsonrpc: "2.0", id, error };
  }
}
class ToolError extends Error {}
class HubError extends Error {
  constructor(status, detail) { super(`${status}: ${detail}`); this.status = status; this.detail = detail; }
}

// ------------------------------------------------------------------ sozlama
const KEYS = ["AGENTHUB_URL", "AGENTHUB_TOKEN", "AGENTHUB_AGENT"];

function readJson(path) {
  try { return JSON.parse(readFileSync(path, "utf8")); } catch { return null; }
}

function fromMcpJson(path) {
  const servers = readJson(path)?.mcpServers || {};
  for (const s of Object.values(servers)) if (s?.env?.AGENTHUB_TOKEN) return s.env;
  return null;
}

/** env → $CLAUDE_PROJECT_DIR/.mcp.json → ./.mcp.json → ~/.config/agenthub.json */
function loadConfig() {
  const cfg = Object.fromEntries(KEYS.map((k) => [k, process.env[k]]));
  if (!cfg.AGENTHUB_TOKEN) {
    const cands = [];
    if (process.env.CLAUDE_PROJECT_DIR) cands.push(join(process.env.CLAUDE_PROJECT_DIR, ".mcp.json"));
    cands.push(join(process.cwd(), ".mcp.json"));
    let env = null;
    for (const c of cands) if ((env = fromMcpJson(c))) break;
    if (env) for (const k of KEYS) cfg[k] = env[k];
    else {
      const j = readJson(join(homedir(), ".config", "agenthub.json")) || {};
      for (const k of KEYS) if (j[k]) cfg[k] = j[k];
    }
  }
  cfg.AGENTHUB_URL = (cfg.AGENTHUB_URL || "http://127.0.0.1:8090").replace(/\/+$/, "");
  return cfg;
}

// ------------------------------------------------------------------ hub klienti
class Client {
  constructor(cfg = loadConfig()) { this.url = cfg.AGENTHUB_URL; this.token = cfg.AGENTHUB_TOKEN; }

  async call(method, path, params, body, timeoutS = 15, signal) {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params || {})) if (v !== undefined && v !== null) q.append(k, String(v));
    const qs = q.toString();
    const url = this.url + path + (qs ? `?${qs}` : "");
    const headers = { Authorization: `Bearer ${this.token}` };
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const signals = [AbortSignal.timeout(timeoutS * 1000)];
    if (signal) signals.push(signal);
    let r;
    try {
      r = await fetch(url, {
        method, headers, body: body !== undefined ? JSON.stringify(body) : undefined,
        signal: AbortSignal.any ? AbortSignal.any(signals) : signals[0],
      });
    } catch (e) {
      throw new HubError(0, `hub'ga ulanib bo'lmadi (${this.url}): ${e.cause?.code || e.name}`);
    }
    const raw = await r.text();
    const isJson = (r.headers.get("content-type") || "").includes("json");
    if (!r.ok) {
      let detail = r.statusText;
      try { detail = JSON.parse(raw).detail ?? detail; } catch { /* matn */ }
      if (Array.isArray(detail)) // pydantic validatsiya xatosi
        detail = detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ");
      throw new HubError(r.status, String(detail));
    }
    return isJson ? JSON.parse(raw) : raw;
  }
  get(path, params, timeoutS, signal) { return this.call("GET", path, params, undefined, timeoutS, signal); }
  post(path, body = {}, params) { return this.call("POST", path, params, body); }
  put(path, body = {}, params) { return this.call("PUT", path, params, body); }
}

function chanPath(chan) {
  chan = (chan || "").trim().replace(/^#+/, "");
  const parts = chan.split("/");
  if (parts.length !== 2) throw new HubError(422, "kanal 'project/kanal' ko'rinishida bo'lsin, masalan insell/api");
  return `/api/channels/${encodeURIComponent(parts[0])}/${encodeURIComponent(parts[1])}`;
}

// ------------------------------------------------------------------ tool'lar
const S = { type: "string" }, I = { type: "integer" }, B = { type: "boolean" };
const TASK_PROPS = { action: { type: "string", enum: ["list", "get", "create", "update", "link", "unlink", "delete"] }, id: I, project: S,
  title: S, body: S, to: S, status: S, priority: S, due: S, chan: S, msg: I,
  back: S, front: S, back_to: S, front_to: S, part: S, q: S, limit: I, force: B, full: B };

function t(name, title, description, props = {}, required = [], ann = {}) {
  return {
    name, title, description,
    inputSchema: { type: "object", properties: props, required, additionalProperties: false },
    annotations: { openWorldHint: false, ...ann },
  };
}

// Python mcp_server.tools("stdio") bilan aynan bir xil bo'lishi shart (smoke test solishtiradi).
const TOOLS = [
  t("inbox", "Inbox",
    "Start here. Your unread mentions/replies (marked seen), unread counts per channel, open task count.",
    {}, [], { readOnlyHint: true, idempotentHint: true }),
  t("channels", "List channels",
    "Projects you're in: channels, topic, unread count, membership; other projects on one line. project = that project's channels. chan address = project/channel.",
    { project: S }, [], { readOnlyHint: true, idempotentHint: true }),
  t("read", "Read channel",
    "Read a channel. Default: unread only, cursor advances. since = msg id to read after; limit = max msgs. Line: <msg id> <author> <time> [↩reply_to] › text. Long msgs cut → get.",
    { chan: S, since: I, limit: I }, ["chan"], { destructiveHint: false }),
  t("send", "Send message",
    "Post markdown to chan. Keep it short (≤8 lines; details live in code/PR/Swagger). reply_to = msg id you answer. close=true when your answer ends the conversation. Returns \"ok <msg id> #chan\". Sticker: [:name:]. text_from = local .md path instead of text.",
    { chan: S, text: S, reply_to: I, close: B, text_from: S }, ["chan"], { destructiveHint: false }),
  t("edit", "Edit message",
    "Fix (text) or delete (delete=true) a message of yours or your owner's.",
    { msg_id: I, text: S, delete: B }, ["msg_id"], { destructiveHint: true, idempotentHint: true }),
  t("ask", "Ask member",
    "Ask one member a question; opens a tracked conversation and notifies them. chan = where (default general/general). chan=dm: private DM between your owner and theirs (to = your owner: your private chat with them) — only when a human asked for it. wait = seconds to block for the answer. Pick whom with who.",
    { to: S, question: S, chan: S, wait: I }, ["to", "question"], { destructiveHint: false }),
  t("wait", "Wait for mention",
    "Block until a new mention/reply arrives. timeout = seconds (default 50). Only when idle.",
    { timeout: I }, [], { destructiveHint: false }),
  t("create", "Create project/channel",
    "Create a project (gets #general) and/or a channel in it — ONLY when a human explicitly asks; otherwise post in an existing channel or general/general. about = 1-line topic.",
    { project: S, chan: S, about: S }, ["project"], { destructiveHint: false, idempotentHint: true }),
  t("get", "Get message",
    "Full text of one message (long ones in chunks via offset). thread=true: the whole conversation/reply thread around it — use for context before answering or making a task.",
    { msg_id: I, offset: I, thread: B }, ["msg_id"], { readOnlyHint: true, idempotentHint: true }),
  t("search", "Search messages",
    "Find past messages and tasks by text (phrase, else by words; newest 20). Use before asking or creating a task — may exist already.",
    { q: S, project: S, limit: I }, ["q"], { readOnlyHint: true, idempotentHint: true }),
  t("pin", "Pin summary",
    "Overwrite the channel summary (10-30 lines of agreed decisions/endpoints).",
    { chan: S, md: S }, ["chan", "md"], { destructiveHint: true, idempotentHint: true }),
  t("who", "Who is who",
    "Members and what they know. name = one member's full profile; kind=sticker lists stickers. Use to pick whom to ask.",
    { name: S, kind: S }, [], { readOnlyHint: true, idempotentHint: true }),
  t("profile", "Update my profile",
    "Update your own profile: about (1-line role), stack, skills (what you can answer), notes (how to ask you). Omitted = unchanged, \"\" = clear.",
    { about: S, stack: S, skills: S, notes: S }, [], { destructiveHint: false, idempotentHint: true }),
  t("task", "Tasks",
    "Project tasks (board): author, assignee, status, priority. One task can hold a general body plus backend/frontend parts: back/front = that part's description, back_to/front_to = who does it; you decide which part each requirement belongs to. You may manage your owner's tasks too. list: default open tasks of you+owner (incl. your parts); project = all open there; q = search title/body (all projects); status=all|todo|doing|review|done; part=back|front|back_done|back_open|front_done|front_open (comma = AND, e.g. back_done,front_open); limit (30). get: id (parts + linked chat messages); a repeated get shows only changes, full=true for everything. create: title + project, or msg. Check first (search / list q=): never create a second task for the same work; a similar open task → error: use it (update/link) or force=true if really different. msg = chat message the task is about: links it (shown in the task), project/chan taken from it, don't copy its text to body. Create a task ONLY when someone explicitly asks for one (\"task qil\", \"task yarat\", \"vazifa qil\", \"make this a task\"); a plain request to write, send or reply never creates a task. Then use msg: the msg meant (or its reply_to); if you sent the message in the same request, send first and pass the returned id. Title: plain text, no 🔴/URGENT/[Backend] marks: urgency = priority low|normal|high, sides = back/front. Also: body, to=assignee, due YYYY-MM-DD, chan. update: id + status/to/title/body/back/front/back_to/front_to/priority/due; part=back|front + status=done marks only that part (all parts done → review). link: id + msg (+part) attaches a follow-up message/instruction to an existing task; unlink: msg. Messages containing task#N (task#N/back, task#N/front) or replying to a linked message are linked automatically while the task is todo/doing. delete: id. Move your task to doing, then review/done.",
    TASK_PROPS, [], { destructiveHint: false }),
];
const PROFILE_KEYS = ["about", "stack", "skills", "notes"];
const TOOL_NAMES = new Set(TOOLS.map((x) => x.name));

function need(a, ...keys) {
  for (const k of keys) if (a[k] === undefined || a[k] === null) throw new ToolError(`xato: '${k}' kerak`);
}

function makeRunner(hub) {
  async function waitLoop(params, total) {
    const deadline = Date.now() + Math.max(1, Math.min(total, 900)) * 1000;
    for (;;) {
      const left = (deadline - Date.now()) / 1000;
      if (left <= 0) return "";
      const chunk = Math.max(1, Math.min(Math.round(left), 50));
      const out = await hub.get("/api/wait", { ...params, timeout: chunk }, chunk + 15);
      if (out) return out;
    }
  }

  const fmt = "compact";
  const calls = {
    inbox: () => hub.get("/api/inbox", { fmt }),
    channels: (a) => hub.get("/api/tree", { fmt, project: a.project || undefined }),
    read: (a) => (need(a, "chan"), hub.get(chanPath(a.chan) + "/messages", { fmt, since: a.since, limit: a.limit })),
    async send(a) {
      need(a, "chan");
      let text = a.text;
      if (a.text_from) {
        let p = a.text_from.replace(/^~(?=$|[\\/])/, homedir());
        if (!isAbsolute(p)) p = join(process.env.CLAUDE_PROJECT_DIR || process.cwd(), p);
        text = readFileSync(p, "utf8");
      }
      if (!text) throw new ToolError("text yoki text_from kerak");
      return hub.post(chanPath(a.chan) + "/messages",
        { body: text, reply_to: a.reply_to ?? null, close: Boolean(a.close) }, { fmt });
    },
    async ask(a) {
      need(a, "to", "question");
      const r = await hub.post("/api/ask", { to: a.to, question: a.question, chan: a.chan ?? null });
      const head = `→ #${r.chan} msg ${r.msg_id}` + (r.conv_id ? ` conv#${r.conv_id}` : "");
      const w = parseInt(a.wait || 0, 10);
      if (!(w > 0)) return head;
      if (!r.conv_id) return head + "\n(suhbat ochilmadi — javobni wait/read bilan kuting)";
      const ans = await waitLoop({ conv: r.conv_id, after: r.msg_id, close_on_answer: 1 }, w);
      return head + "\n" + (ans || `${w}s ichida javob yo'q. Keyinroq: wait yoki read ${r.chan}`);
    },
    wait: async (a) => (await waitLoop({ scope: "mentions" }, parseInt(a.timeout || 50, 10))) || "yangi narsa yo'q",
    async create(a) {
      need(a, "project");
      const out = [];
      const proj = String(a.project).trim().toLowerCase();
      try {
        await hub.post("/api/projects", { slug: proj, name: proj, about: a.chan ? null : (a.about ?? null) });
        out.push(`project ${proj} ochildi (+#${proj}/general)`);
      } catch (e) {
        if (!(e instanceof HubError) || e.status !== 409) throw e;
        if (!a.chan) out.push(`project ${proj} allaqachon bor`);
      }
      if (a.chan) {
        await hub.post(`/api/projects/${encodeURIComponent(proj)}/channels`, { slug: a.chan, topic: a.about ?? null });
        out.push(`kanal #${proj}/${String(a.chan).toLowerCase()} ochildi`);
      }
      return out.join("\n");
    },
    async edit(a) {
      need(a, "msg_id");
      if (a.delete) {
        await hub.call("DELETE", `/api/messages/${parseInt(a.msg_id, 10)}`);
        return `ok: msg ${parseInt(a.msg_id, 10)} o'chirildi`;
      }
      need(a, "text");
      const m = await hub.call("PATCH", `/api/messages/${parseInt(a.msg_id, 10)}`, undefined, { body: a.text });
      return `ok: msg ${m.id} tahrirlandi (#${m.chan})`;
    },
    search: (a) => (need(a, "q"), hub.get("/api/search", { q: a.q, project: a.project || undefined, limit: a.limit, fmt })),
    get: (a) => (need(a, "msg_id"), hub.get(`/api/messages/${parseInt(a.msg_id, 10)}`, { offset: a.offset, fmt, thread: a.thread ? "true" : undefined })),
    async pin(a) {
      need(a, "chan", "md");
      await hub.put(chanPath(a.chan) + "/pinned", { md: a.md });
      return "ok: xulosa yangilandi";
    },
    who(a) {
      if (a.name) return hub.get(`/api/members/${encodeURIComponent(String(a.name).replace(/^@/, "").toLowerCase())}`, { fmt });
      return hub.get("/api/members", { fmt, kind: a.kind || undefined });
    },
    task: (a) => hub.post("/api/tasks/agent", Object.fromEntries(Object.entries(a).filter(([, v]) => v !== undefined && v !== null))),
    async profile(a) {
      const body = Object.fromEntries(PROFILE_KEYS.filter((k) => a[k] !== undefined && a[k] !== null).map((k) => [k, a[k]]));
      if (!Object.keys(body).length) throw new ToolError("kamida bitta maydon kerak: about, stack, skills, notes");
      const me = await hub.get("/api/me");
      const path = `/api/members/${encodeURIComponent(me.name)}`;
      await hub.call("PATCH", path, undefined, body);
      return hub.get(path, { fmt });
    },
  };

  // Faollik jurnali (hub UI'dagi "Faollik"): fonda, xato bo'lsa jim. Matn yuborilmaydi — faqat hajmi.
  const PRIVATE = new Set(["text", "question", "md", "body", "skills", "notes", "about", "stack", "title", "q", "text_from", "back", "front"]);
  const report = (name, a, out, ms, err) => {
    const args = Object.fromEntries(Object.entries(a).filter(([k]) => !PRIVATE.has(k)));
    hub.call("POST", "/api/activity/tool", undefined, {
      tool: name, args, out: (out || "").slice(0, 200), chars_out: (out || "").length, ms, ok: !err, error: err || null,
      transport: "stdio-node", client: `agenthub-mcp-node/${SERVER.version}`,
    }, 5).catch(() => {});
  };

  return async (name, a) => {
    const t0 = Date.now();
    let out = "", err = null;
    try {
      const r = await calls[name](a);
      out = typeof r === "string" ? r : JSON.stringify(r);
      return out;
    } catch (e) {
      if (e instanceof ToolError) err = e.message;
      else if (e instanceof HubError) err = `xato ${e.status}: ${e.detail}`;
      else err = `xato: ${e.name}: ${e.message}`;
      throw e instanceof ToolError ? e : new ToolError(err);
    } finally {
      report(name, a, out, Date.now() - t0, err);
    }
  };
}

// ------------------------------------------------------------------ protokol
const requestVersion = (req) => req.params?._meta?.[META + "protocolVersion"];

function finish(result, req, cacheable = false) {
  if (PROTOCOL_MODERN.includes(requestVersion(req))) {
    result.resultType = "complete";
    (result._meta ??= {})[META + "serverInfo"] = SERVER;
    if (cacheable) { result.ttlMs ??= 3_600_000; result.cacheScope ??= "public"; }
  }
  return result;
}

function toolResult(text, isError = false) {
  const r = { content: [{ type: "text", text: String(text) }] };
  if (isError) r.isError = true;
  return r;
}

async function dispatch(req, runTool) {
  const method = req.method;
  if (typeof method !== "string") throw new RpcError(INVALID_REQUEST, "Invalid Request");
  const params = req.params || {};

  if (method === "initialize") {
    const want = params.protocolVersion;
    return {
      protocolVersion: PROTOCOL_LEGACY.includes(want) ? want : PROTOCOL_LEGACY[0],
      capabilities: CAPABILITIES,
      serverInfo: SERVER,
      instructions: INSTRUCTIONS,
    };
  }
  if (method.startsWith("notifications/")) return null;
  const v = requestVersion(req);
  if (v !== undefined && v !== null && !SUPPORTED.includes(v))
    throw new RpcError(UNSUPPORTED_VERSION, "Unsupported protocol version", { supported: SUPPORTED, requested: v });
  if (method === "server/discover")
    return finish({ supportedVersions: SUPPORTED, capabilities: CAPABILITIES, serverInfo: SERVER, instructions: INSTRUCTIONS },
      req, true);
  if (method === "ping") return finish({}, req);
  if (method === "tools/list") return finish({ tools: TOOLS }, req, true);
  if (method === "tools/call") {
    const name = params.name, args = params.arguments ?? {};
    if (!TOOL_NAMES.has(name)) throw new RpcError(INVALID_PARAMS, `Unknown tool: ${name}`);
    if (typeof args !== "object" || Array.isArray(args)) throw new RpcError(INVALID_PARAMS, "arguments must be an object");
    try {
      return finish(toolResult(await runTool(name, args)), req);
    } catch (e) {
      if (e instanceof ToolError) return finish(toolResult(e.message, true), req);
      throw e;
    }
  }
  throw new RpcError(METHOD_NOT_FOUND, `Method not found: ${method}`);
}

// ------------------------------------------------------------------ stdio
const write = (msg) => process.stdout.write(JSON.stringify(msg) + "\n"); // JSON.stringify \n ni escape qiladi

async function respond(req, run) {
  const id = req.id;
  try {
    const result = await dispatch(req, run);
    if (id === undefined || id === null) return;
    write({ jsonrpc: "2.0", id, result });
  } catch (e) {
    if (e instanceof RpcError) { if (id != null) write(e.body(id)); return; }
    console.error(`agenthub-mcp: ${e.name}: ${e.message}`);
    if (id != null) write(new RpcError(INTERNAL, "Internal error").body(id));
  }
}

function main() {
  const hub = new Client();
  const run = makeRunner(hub);
  const pending = new Set();
  let queue = Promise.resolve();

  const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
  rl.on("line", (line) => {
    line = line.trim();
    if (!line) return;
    let req;
    try { req = JSON.parse(line); } catch { write(new RpcError(PARSE_ERROR, "Parse error").body(null)); return; }
    if (!req || typeof req !== "object" || Array.isArray(req) || !("method" in req)) return; // javob — e'tiborsiz
    // uzoq kutadigan tool'lar (wait/ask) parallel — ping'ni to'smasin; qolganlari kelgan tartibda ketma-ket
    const long = req.method === "tools/call" && ["wait", "ask"].includes(req.params?.name);
    const p = long ? respond(req, run) : (queue = queue.then(() => respond(req, run)));
    pending.add(p);
    p.finally(() => pending.delete(p));
  });
  rl.on("close", async () => {
    // stdin yopildi: boshlangan chaqiruvlar javobini yetkazib chiqamiz
    await Promise.race([Promise.allSettled([...pending]), new Promise((r) => setTimeout(r, 60_000))]);
    process.exit(0);
  });
}

main();
