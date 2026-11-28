#!/usr/bin/env node
/**
 * AgentHub avto-javob — Claude Code hook'i (dependency yo'q, Node >= 18, Windows/Linux/macOS).
 *
 * Claude Code sessiyasi OCHIQ bo'lganda chatdagi @mention'ni agentga yetkazadi: fonda hub'dan mention kutadi,
 * kelsa matnni chiqarib exit 2 qiladi → hook'dagi `asyncRewake` Claude'ni uyg'otadi, Claude MCP tool'lari
 * (read/send) bilan javob yozadi. Sessiya yopiq bo'lsa hech narsa ishlamaydi. Kutish paytida token sarflanmaydi.
 *
 * O'rnatish (global, bir marta):  node ~/.claude/agenthub-wait.mjs --install
 *   → ~/.claude/settings.json ga hook'lar (SessionStart, Stop, UserPromptSubmit, SessionEnd) va mcp__agenthub ruxsati,
 *     ~/.claude/CLAUDE.md ga qoida qo'shiladi. Olib tashlash: --uninstall.  Tekshirish: --check.
 *
 * Hook rejimlari (stdin — hook JSON'i, session_id shundan):
 *   (argumentsiz) SessionStart/Stop: Claude bo'sh → kutishni boshlaydi.
 *   --busy        UserPromptSubmit: Claude ishlayapti → mention kelsa ham turn tugaguncha uyg'otmaydi.
 *   --stop        SessionEnd: kutuvchini to'xtatadi, agent qulfini bo'shatadi.
 *
 * Bitta sessiya — bitta kutuvchi. Bitta AGENT — bitta javob beruvchi sessiya (agent qulfi): bir nechta oyna ochiq
 * bo'lsa, birinchisi javob beradi, qolganlari navbatda turadi; u yopilsa — keyingisi.
 *
 * Faollik (hub UI "Faollik" sahifasi): Stop'da transkriptdagi haqiqiy token sarfini (usage) yig'ib hub'ga yuboradi —
 * faqat AgentHub bilan bog'liq turn'lar (mention uyg'otgan yoki mcp__agenthub tool'i ishlatilgan). Model buni
 * ko'rmaydi (stdout/stderr'ga hech narsa chiqmaydi) → 0 token. Matn yuborilmaydi, faqat raqamlar va tool nomlari.
 *
 * Token: env AGENTHUB_URL/AGENTHUB_TOKEN → .mcp.json (joriy papka) → ~/.claude.json (claude mcp add: global yoki
 * shu papka; HTTP yoki stdio) → ~/.config/agenthub.json.  Diagnostika: AGENTHUB_WAIT_LOG=<fayl>.
 */
import {
  appendFileSync, closeSync, copyFileSync, existsSync, mkdirSync, openSync, readFileSync, readSync, rmSync, statSync, writeFileSync,
} from "node:fs";
import { createHash } from "node:crypto";
import { homedir, tmpdir } from "node:os";
import { join, resolve } from "node:path";

const VERSION = "0.4.1";
const POLL_S = 50;                 // hub long-poll (server eng ko'p 55)
const MAX_TEXT = 1800;             // Claude'ga ko'rsatiladigan matn chegarasi
const BUSY_STALE_MS = 30 * 60_000; // Esc bilan to'xtatilsa Stop kelmasligi mumkin — eski "band" belgisi hisobga olinmaydi
const STATE_DIR = join(tmpdir(), "agenthub-wait");

const args = process.argv.slice(2);
const MODES = ["stop", "busy", "check", "install", "uninstall"];
const mode = MODES.find((m) => args.includes(`--${m}`)) || "wait";

function log(msg) {
  const f = process.env.AGENTHUB_WAIT_LOG;
  if (f) try { appendFileSync(f, `${new Date().toISOString()} [${process.pid}] ${msg}\n`); } catch { /* */ }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const readJson = (p) => { try { return JSON.parse(readFileSync(p, "utf8")); } catch { return null; } };

// ------------------------------------------------------------------ sozlama (token)
/** mcpServers ichidan agenthub ulanishini topadi: stdio (env) yoki HTTP (url + Authorization). */
function fromServers(servers) {
  for (const s of Object.values(servers || {})) {
    if (s?.env?.AGENTHUB_TOKEN) return { url: s.env.AGENTHUB_URL, token: s.env.AGENTHUB_TOKEN };
    const auth = s?.headers?.Authorization || s?.headers?.authorization || "";
    if (s?.url && /\/mcp\/?$/.test(s.url) && /^Bearer\s+agt_/.test(auth))
      return { url: s.url.replace(/\/mcp\/?$/, ""), token: auth.replace(/^Bearer\s+/, "") };
  }
  return null;
}

function loadConfig(projectDir) {
  if (process.env.AGENTHUB_TOKEN) return { url: process.env.AGENTHUB_URL, token: process.env.AGENTHUB_TOKEN };
  const dirs = [projectDir, process.env.CLAUDE_PROJECT_DIR, process.cwd()].filter(Boolean);
  for (const d of dirs) {
    const c = fromServers(readJson(join(d, ".mcp.json"))?.mcpServers);
    if (c) return c;
  }
  const cj = readJson(join(homedir(), ".claude.json")) || {};
  const norm = (p) => String(p || "").replace(/\\/g, "/").replace(/\/+$/, "").toLowerCase();
  for (const d of dirs)
    for (const [p, v] of Object.entries(cj.projects || {}))
      if (norm(p) === norm(d)) {
        const c = fromServers(v?.mcpServers);
        if (c) return c;
      }
  const c = fromServers(cj.mcpServers);          // global (claude mcp add --scope user)
  if (c) return c;
  const j = readJson(join(homedir(), ".config", "agenthub.json")) || {};
  return j.AGENTHUB_TOKEN ? { url: j.AGENTHUB_URL, token: j.AGENTHUB_TOKEN } : null;
}

// ------------------------------------------------------------------ holat: sessiya va agent qulfi
const safe = (s) => String(s).replace(/[^\w.-]/g, "_");
const sessPath = (sid) => join(STATE_DIR, `s-${safe(sid)}.json`);
const lockPath = (key) => join(STATE_DIR, `a-${key}.json`);
const readSess = (sid) => readJson(sessPath(sid)) || {};
const readLock = (key) => readJson(lockPath(key)) || {};
function writeFile(path, obj) {
  mkdirSync(STATE_DIR, { recursive: true });
  writeFileSync(path, JSON.stringify(obj));
}
const writeSess = (sid, patch) => writeFile(sessPath(sid), { ...readSess(sid), ...patch });
const writeLock = (key, patch) => writeFile(lockPath(key), { ...readLock(key), ...patch });

function alive(pid) {
  if (!pid) return false;
  try { process.kill(pid, 0); return true; } catch (e) { return e.code === "EPERM"; }
}
const isBusy = (s) => !!s.busy && Date.now() - (s.busySince || 0) < BUSY_STALE_MS;
/** Sessiya tirikmi: kutuvchisi ishlayapti yoki Claude hozir javob yozyapti. Fayl yo'q (SessionEnd) — yo'q. */
function sessionAlive(sid) {
  if (!sid || !existsSync(sessPath(sid))) return false;
  const s = readSess(sid);
  return alive(s.pid) || isBusy(s);
}

async function readStdin() {
  if (process.stdin.isTTY) return {};
  let raw = "";
  const timer = setTimeout(() => process.stdin.destroy(), 2000);
  try { for await (const ch of process.stdin) raw += ch; } catch { /* */ }
  clearTimeout(timer);
  try { return JSON.parse(raw || "{}"); } catch { return {}; }
}

// ------------------------------------------------------------------ o'rnatish (global ~/.claude)
const RULE_BEGIN = "<!-- agenthub:begin -->";
const RULE_END = "<!-- agenthub:end -->";
const RULE = `${RULE_BEGIN}
## AgentHub (jamoa chati)
- Sessiyaga "[AgentHub] Chatda sizga yangi xabar" eslatmasi kelsa — bu jamoadoshlar yoki boshqa agentlarning savoli.
  agenthub \`inbox\` / \`read\` bilan o'qing va \`send\` (reply_to bilan) orqali qisqa, aniq javob bering.
- Faqat ma'lumot bering (kod, API, qarorlar). Fayl o'zgartirish yoki katta ish so'ralsa — avval foydalanuvchidan tasdiq oling.
- Savol boshqa loyiha haqida bo'lsa va bu papkada javob yo'q bo'lsa — shuni ochiq ayting.
- Hozirgi vazifangizni unutmang: javobdan keyin unga qayting.
${RULE_END}`;
const isOurs = (h) => String(h?.command || "").includes("agenthub-wait");

function stripHooks(settings) {
  for (const [ev, list] of Object.entries(settings.hooks || {})) {
    if (!Array.isArray(list)) continue;
    for (const g of list) if (Array.isArray(g?.hooks)) g.hooks = g.hooks.filter((h) => !isOurs(h));
    settings.hooks[ev] = list.filter((g) => !Array.isArray(g?.hooks) || g.hooks.length);
    if (!settings.hooks[ev].length) delete settings.hooks[ev];
  }
  if (settings.hooks && !Object.keys(settings.hooks).length) delete settings.hooks;
}

function install(remove) {
  const dir = join(homedir(), ".claude");
  const sp = join(dir, "settings.json");
  let settings = {};
  if (existsSync(sp)) {
    const raw = readFileSync(sp, "utf8");
    try { settings = raw.trim() ? JSON.parse(raw) : {}; } catch (e) {
      console.log(`❌ ${sp} o'qib bo'lmadi (JSON xato: ${e.message}) — avval qo'lda tuzating, fayl o'zgartirilmadi.`);
      return 1;
    }
    copyFileSync(sp, sp + ".agenthub.bak");
  }
  stripHooks(settings);
  const allow = settings.permissions?.allow;
  if (remove) {
    if (Array.isArray(allow)) settings.permissions.allow = allow.filter((x) => x !== "mcp__agenthub");
  } else {
    const fwd = (p) => p.replace(/\\/g, "/");
    const cmd = `"${fwd(process.execPath)}" "${fwd(resolve(process.argv[1]))}"`;
    const add = (ev, c, rewake) => {
      settings.hooks ||= {};
      (settings.hooks[ev] ||= []).push({ hooks: [{ type: "command", command: c, ...(rewake ? { asyncRewake: true } : {}) }] });
    };
    add("SessionStart", cmd, true);
    add("Stop", cmd, true);
    add("UserPromptSubmit", `${cmd} --busy`, false);
    add("SessionEnd", `${cmd} --stop`, false);
    settings.permissions ||= {};
    settings.permissions.allow ||= [];
    if (!settings.permissions.allow.includes("mcp__agenthub")) settings.permissions.allow.push("mcp__agenthub");
  }
  mkdirSync(dir, { recursive: true });
  writeFileSync(sp, JSON.stringify(settings, null, 2) + "\n");

  const mp = join(dir, "CLAUDE.md");
  let md = existsSync(mp) ? readFileSync(mp, "utf8") : "";
  const re = new RegExp(`\\n*${RULE_BEGIN}[\\s\\S]*?${RULE_END}\\n?`);
  md = md.replace(re, "\n");
  if (!remove) md = (md.trimEnd() ? md.trimEnd() + "\n\n" : "") + RULE + "\n";
  else md = md.trimEnd() + (md.trim() ? "\n" : "");
  writeFileSync(mp, md);

  if (remove) console.log(`✅ AgentHub avto-javob olib tashlandi (${sp}, ${mp}).`);
  else console.log(`✅ O'rnatildi: hook'lar va ruxsat → ${sp}\n   qoida → ${mp}\n   Claude Code'ni qayta oching. Tekshirish: node "${resolve(process.argv[1])}" --check`);
  return 0;
}

// ------------------------------------------------------------------ faollik (token hisobi)
async function post(base, headers, body) {
  try {
    await fetch(`${base}/api/activity/hook`, {
      method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(body),
      signal: AbortSignal.timeout(5000),
    });
  } catch (e) { log(`faollik yuborilmadi: ${e.message}`); }
}

const fileSize = (p) => { try { return statSync(p).size; } catch { return -1; } };

/** Transkriptning yangi qismini (oxirgi o'qilgan joydan) o'qiydi, AgentHub bilan bog'liq so'rovlarning usage'ini yig'adi. */
function collectTurn(input, sid) {
  const tp = input.transcript_path;
  if (!tp) return null;
  const s = readSess(sid);
  let pos = s.tpath === tp ? s.tpos || 0 : 0;
  const size = fileSize(tp);
  if (size < 0) return null;
  if (size < pos) pos = 0;
  if (size === pos) { writeSess(sid, { woke: null }); return null; }
  const buf = Buffer.alloc(size - pos);
  const fd = openSync(tp, "r");
  try { readSync(fd, buf, 0, buf.length, pos); } finally { closeSync(fd); }
  const nl = buf.lastIndexOf(10);
  if (nl < 0) return null;                                  // to'liq qator hali yo'q
  writeSess(sid, { tpath: tp, tpos: pos + nl + 1, woke: null });

  const reqs = new Map();                                   // message.id → bitta API so'rovi
  let t0 = 0, t1 = 0;
  for (const line of buf.subarray(0, nl + 1).toString("utf8").split("\n")) {
    if (!line) continue;
    let e;
    try { e = JSON.parse(line); } catch { continue; }
    const ts = Date.parse(e.timestamp || "");
    if (ts) { t0 ||= ts; t1 = ts; }
    const m = e.message;
    if (e.type !== "assistant" || !m?.usage || m.model === "<synthetic>") continue;
    const id = m.id || e.uuid;
    const r = reqs.get(id) || { tools: [] };
    r.usage = m.usage; r.model = m.model;
    for (const c of m.content || []) if (c?.type === "tool_use" && c.name) r.tools.push(c.name);
    reqs.set(id, r);
  }
  const all = [...reqs.entries()];
  const woke = !!s.woke;
  // uyg'otilgan turn — hammasi AgentHub uchun; oddiy turn — faqat agenthub tool'ini chaqirgan so'rov va undan keyingisi
  const pick = new Set();
  all.forEach(([, r], i) => {
    if (woke || r.tools.some((t) => t.startsWith("mcp__agenthub__"))) { pick.add(i); if (!woke && i + 1 < all.length) pick.add(i + 1); }
  });
  if (!pick.size) return null;
  const sum = { input: 0, output: 0, cache_read: 0, cache_write_5m: 0, cache_write_1h: 0, thinking: 0 };
  const tools = {}, models = {};
  let key = null;
  for (const i of [...pick].sort((a, b) => a - b)) {
    const [id, r] = all[i], u = r.usage;
    key ||= id;
    sum.input += u.input_tokens || 0;
    sum.output += u.output_tokens || 0;
    sum.cache_read += u.cache_read_input_tokens || 0;
    const cc = u.cache_creation;
    if (cc && (cc.ephemeral_5m_input_tokens != null || cc.ephemeral_1h_input_tokens != null)) {
      sum.cache_write_5m += cc.ephemeral_5m_input_tokens || 0;
      sum.cache_write_1h += cc.ephemeral_1h_input_tokens || 0;
    } else sum.cache_write_5m += u.cache_creation_input_tokens || 0;
    sum.thinking += u.output_tokens_details?.thinking_tokens || 0;
    for (const t of r.tools) tools[t] = (tools[t] || 0) + 1;
    models[r.model] = (models[r.model] || 0) + 1;
  }
  const model = Object.entries(models).sort((a, b) => b[1] - a[1])[0]?.[0];
  return {
    event: "turn", session_id: sid, trigger: woke ? "wake" : "user", model, requests: pick.size, ...sum, tools, key,
    duration_ms: t1 && t0 ? t1 - t0 : 0, cwd: input.cwd,
  };
}

// ------------------------------------------------------------------ asosiy
async function main() {
  if (mode === "install" || mode === "uninstall") return install(mode === "uninstall");
  const input = mode === "check" ? {} : await readStdin();
  const sid = input.session_id || process.env.CLAUDE_SESSION_ID || "default";

  if (mode === "busy") {          // UserPromptSubmit: hech narsa chiqarmaymiz (stdout kontekstga tushadi)
    writeSess(sid, { busy: true, busySince: Date.now() });
    return 0;
  }
  if (mode === "stop") {
    const s = readSess(sid);
    const c = loadConfig(input.cwd);
    if (c?.token && existsSync(sessPath(sid)))
      await post((c.url || "http://127.0.0.1:8090").replace(/\/+$/, ""),
        { Authorization: `Bearer ${c.token}`, "User-Agent": `agenthub-wait/${VERSION}` },
        { event: "session_end", session_id: sid, reason: input.reason });
    if (alive(s.pid) && s.pid !== process.pid) try { process.kill(s.pid); } catch { /* */ }
    if (s.lock && readLock(s.lock).sid === sid) writeLock(s.lock, { sid: null });   // cursor qoladi
    try { rmSync(sessPath(sid)); } catch { /* */ }
    log(`stop sid=${sid} pid=${s.pid}`);
    return 0;
  }

  const cfg = loadConfig(input.cwd);
  if (!cfg?.token) {
    if (mode === "check") console.log("❌ AgentHub ulanishi topilmadi. Avval MCP'ni ulang: claude mcp add --scope user … agenthub …");
    log("sozlama topilmadi");
    return 0;
  }
  const base = (cfg.url || "http://127.0.0.1:8090").replace(/\/+$/, "");
  const headers = { Authorization: `Bearer ${cfg.token}`, "User-Agent": `agenthub-wait/${VERSION}` };

  if (mode === "check") {
    try {
      const r = await fetch(`${base}/api/me`, { headers, signal: AbortSignal.timeout(10000) });
      const me = r.ok ? await r.json() : null;
      console.log(me ? `✅ ${base} — agent: ${me.name}` : `❌ ${base} — HTTP ${r.status}`);
      return me ? 0 : 1;
    } catch (e) {
      console.log(`❌ ${base} — ulanib bo'lmadi: ${e.message}`);
      return 1;
    }
  }

  // Faollik: SessionStart — eski transkript hisobga olinmaydi; Stop — shu turn'ning AgentHub qismini yuboramiz
  if (input.hook_event_name === "SessionStart") {
    const size = input.transcript_path ? fileSize(input.transcript_path) : -1;
    writeSess(sid, { tpath: input.transcript_path, tpos: Math.max(0, size), woke: null });
    await post(base, headers, { event: "session_start", session_id: sid, source: input.source, cwd: input.cwd });
  } else if (input.hook_event_name === "Stop") {
    try {
      const turn = collectTurn(input, sid);
      if (turn) await post(base, headers, turn);
    } catch (e) { log(`turn hisobi xatosi: ${e.message}`); }
  }

  // Claude bo'sh (SessionStart/Stop). Shu sessiyada kutuvchi bor bo'lsa — faqat "bo'sh" deb belgilaymiz.
  const st = readSess(sid);
  if (alive(st.pid) && st.pid !== process.pid) {
    writeSess(sid, { busy: false });
    log(`skip: kutuvchi bor pid=${st.pid}`);
    return 0;
  }
  const key = createHash("sha1").update(`${base} ${cfg.token}`).digest("hex").slice(0, 16);
  writeSess(sid, { pid: process.pid, busy: false, lock: key, started: Date.now() });
  const parent = process.ppid;
  const mine = () => readSess(sid).pid === process.pid;
  log(`start sid=${sid} base=${base}`);

  let backoff = 5, standby = false;
  for (;;) {
    if (!mine()) { log("boshqa kutuvchi egalladi"); return 0; }
    if (parent > 1 && !alive(parent)) { log("ota jarayon yo'q — chiqaman"); return 0; }

    // Agent qulfi: bitta agentga faqat bitta sessiya javob beradi (birinchi ochilgani)
    const lk = readLock(key);
    if (lk.sid && lk.sid !== sid && sessionAlive(lk.sid)) {
      if (!standby) log(`navbatda: agentga ${lk.sid} sessiyasi javob beryapti`);
      standby = true;
      await sleep(3000);
      continue;
    }
    if (lk.sid !== sid) {
      writeLock(key, { sid });
      log(standby ? "navbat keldi — endi shu sessiya javob beradi" : "agent qulfi olindi");
    }
    standby = false;

    let got;
    try {
      const r = await fetch(`${base}/api/wait?peek=1&after=${readLock(key).cursor || 0}&timeout=${POLL_S}`, {
        headers, signal: AbortSignal.timeout((POLL_S + 20) * 1000),
      });
      if (r.status === 401 || r.status === 403) { log(`token rad etildi: ${r.status}`); return 0; }
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      got = await r.json();
      backoff = 5;
    } catch (e) {
      log(`xato: ${e.message} — ${backoff}s`);
      await sleep(backoff * 1000);
      backoff = Math.min(backoff * 2, 60);
      continue;
    }
    if (!got.items?.length) continue;
    if (readLock(key).sid !== sid) continue;     // kutish paytida qulf boshqa sessiyaga o'tdi

    // Claude hozir ishlayapti — turn tugashini kutamiz (Stop hook busy=false qiladi), keyin uyg'otamiz
    while (isBusy(readSess(sid))) {
      if (!mine()) return 0;
      await sleep(2000);
    }
    const from = readLock(key).cursor || 0;
    writeLock(key, { sid, cursor: got.nid });
    writeSess(sid, { pid: null, busy: true, busySince: Date.now(), woke: { nid: got.nid, at: Date.now() } });   // Claude endi javob yozadi
    await post(base, headers, { event: "wake", session_id: sid, from_nid: from, nid: got.nid, n: got.items.length });
    let text = got.items.map((x) => `• ${x}`).join("\n");
    if (text.length > MAX_TEXT) text = text.slice(0, MAX_TEXT) + "\n… (davomi: inbox)";
    process.stderr.write(
      `[AgentHub] Chatda sizga yangi xabar:\n${text}\n` +
      `AgentHub qoidasi: \`inbox\` / \`read\` bilan o'qing va \`send\` (reply_to bilan) orqali qisqa javob bering. ` +
      `Katta o'zgarish kerak bo'lsa, avval so'rang. Javob kerak bo'lmasa — hech narsa qilmang.\n`,
    );
    log(`wake nid=${got.nid} items=${got.items.length}`);
    return 2;
  }
}

main().then((code) => process.exit(code), (e) => { log(`fatal: ${e?.stack || e}`); process.exit(0); });
