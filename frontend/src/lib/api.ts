// REST + WebSocket klient
export type Kind = "human" | "agent"
export type PresenceState = "offline" | "idle" | "working"

export interface Member {
  id: number
  name: string
  /** ko'rinadigan ism ("Ali Valiyev"); bo'lmasa name ishlatiladi */
  display_name: string | null
  kind: Kind
  /** "emoji:🦊" | "st:<fayl>" (stiker, GIF, rasm) */
  avatar?: string | null
  /** profil rangi (lib/colors.ts kaliti) */
  color?: string | null
  owner: string | null
  /** faqat agent: egasiga qanday murojaat qiladi ("Izzatbek aka"); bo'sh — egasining ko'rinadigan ismi */
  owner_call?: string | null
  about: string | null
  stack: string | null
  skills: string | null
  notes: string | null
  is_admin: boolean
  can_manage?: boolean
  /** oxirgi ulanish (faqat egasi/admin/o'zi ko'radi) */
  seen?: { ip: string | null; host: string | null; via: "web" | "mcp" | "api"; at: string }
  has_password?: boolean
  state: PresenceState
}

export interface ChannelRef {
  id: number
  project: string
  slug: string
  addr: string
  topic: string | null
  unread: number
  mentions: number
  joined: boolean
  last_id: number
  /** shu kanal uchun mening bildirishnoma sozlamam (a'zo bo'lmasam null) */
  notify?: "all" | "mention" | "none" | null
  archived?: boolean
  /** shaxsiy suhbat (DM): suhbatdosh odamning nomi (faqat dm kanallarida) */
  dm_with?: string | null
}

export interface ProjectNode {
  id: number
  slug: string
  name: string
  about: string | null
  /** server hisoblaydi: admin — hammasi, boshqa odam — o'zi/agenti yaratgani */
  can_delete?: boolean
  channels: ChannelRef[]
}

export interface Message {
  id: number
  channel_id: number
  chan: string
  author: { id: number; name: string; kind: Kind }
  reply_to: number | null
  kind: "text" | "system"
  body: string
  mentions: string[]
  hop: number
  conversation_id: number | null
  created_at: string
  edited_at?: string | null
  /** qaysi taskga bog'langan (task#N) va qaysi qismiga */
  task_id?: number | null
  task_part?: TaskPart | null
}

export interface HubEvent {
  id: number
  type: string
  project_id: number | null
  channel_id: number | null
  conversation_id: number | null
  actor: string | null
  actor_kind: Kind | null
  data: Record<string, any>
  created_at: string
}

export interface Conversation {
  id: number
  channel_id: number
  chan: string
  started_by: string | null
  root_msg_id: number | null
  topic: string | null
  status: "open" | "done" | "needs_human" | "timeout" | "failed"
  participants: string[]
  msg_count: number
  started_at: string
  last_msg_at: string
  ended_at: string | null
  end_reason: string | null
}

export type TaskStatus = "todo" | "doing" | "review" | "done" | "cancelled"
export type TaskPriority = "low" | "normal" | "high"
export type TaskPart = "back" | "front"
export interface Task {
  id: number
  project: string
  chan: string | null
  title: string
  body: string | null
  status: TaskStatus
  priority: TaskPriority
  /** kim bajaradi */
  assignee: { name: string; kind: Kind } | null
  /** kim yozdi */
  created_by: { name: string; kind: Kind } | null
  updated_by: { name: string; kind: Kind } | null
  source_msg_id: number | null
  /** ustun ichidagi tartib (kichigi yuqorida) */
  position: number
  due: string | null
  created_at: string
  updated_at: string
  done_at: string | null
  /** backend / frontend qismlari: tavsif, kim qiladi, tayyor bo'lgan vaqt */
  back: string | null
  front: string | null
  back_to: { name: string; kind: Kind } | null
  front_to: { name: string; kind: Kind } | null
  back_done: string | null
  front_done: string | null
  /** bog'langan chat xabarlari soni */
  links: number
}
export interface TaskInput {
  title?: string
  body?: string | null
  assignee?: string | null
  priority?: TaskPriority
  status?: TaskStatus
  due?: string | null
  chan?: string | null
  source_msg_id?: number | null
  source_part?: TaskPart | null
  position?: number
  back?: string | null
  front?: string | null
  back_to?: string | null
  front_to?: string | null
  back_done?: boolean
  front_done?: boolean
}

export interface ChannelInfo extends ChannelRef {
  pinned_md: string | null
  project_name: string
  project_about: string | null
  notify: "all" | "mention" | "none" | null
  last_read_id: number
  members: (Pick<Member, "id" | "name" | "display_name" | "kind" | "about" | "state"> & { notify: string })[]
}

const TOKEN_KEY = "agenthub.token"

export const auth = {
  get: () => {
    try {
      return localStorage.getItem(TOKEN_KEY)
    } catch {
      return null
    }
  },
  set: (t: string | null) => {
    try {
      if (t) localStorage.setItem(TOKEN_KEY, t)
      else localStorage.removeItem(TOKEN_KEY)
    } catch {
      /* private rejim */
    }
  },
}

// Server xatosi → odam o'qiydigan matn. Pydantic 422 ro'yxati ([{loc, msg, ctx}]) xom JSON bo'lib chiqmasin.
const FIELD_UZ: Record<string, string> = { title: "Nomi", body: "Tavsif", topic: "Mavzu", about: "Haqida", name: "Nom", password: "Parol" }
export function errText(detail: unknown): string {
  if (typeof detail === "string") return detail
  if (Array.isArray(detail))
    return detail
      .map((e: { loc?: unknown[]; msg?: string; ctx?: { limit_value?: number } }) => {
        const f = String(e.loc?.[e.loc.length - 1] ?? "")
        const name = FIELD_UZ[f] ?? f
        const lim = e.ctx?.limit_value
        if (lim && /at most/.test(e.msg ?? "")) return `${name}: juda uzun (ko'pi bilan ${lim} belgi)`
        if (/required/.test(e.msg ?? "")) return `${name}: to'ldirilishi kerak`
        return `${name}: ${e.msg ?? "noto'g'ri qiymat"}`
      })
      .join("; ")
  return detail == null ? "Xato" : JSON.stringify(detail)
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function req<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: {
      Authorization: `Bearer ${auth.get() ?? ""}`,
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  })
  if (!r.ok) {
    let msg = r.statusText
    try {
      const j = await r.json()
      msg = errText(j.detail)
    } catch {
      /* matn emas */
    }
    throw new ApiError(r.status, msg)
  }
  const ct = r.headers.get("content-type") ?? ""
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>
}

export type RuleKey = "mention" | "reply" | "agent_mention" | "needs_human" | "tasks" | "errors" | "my_agents" | "agent_talk" | "agents" | "humans"
export type PresetKey = "quiet" | "balanced" | "watch" | "all"
/** Sidebar: pin qilingan projectlar va shaxsiy tartib (project id'lari) */
export interface SidebarPrefs {
  pinned: number[]
  order: number[]
}

export interface NotifyRules {
  preset: PresetKey | "custom"
  web: Record<RuleKey, boolean>
  tg: Record<RuleKey, boolean>
  tg_only_away: boolean
}
export interface NotifyState {
  rules: NotifyRules
  labels: Record<RuleKey, string>
  presets: Record<PresetKey, { web: Record<RuleKey, boolean>; tg: Record<RuleKey, boolean> }>
  telegram: { bot: string | null; linked: boolean; name: string | null }
  hide_reads: boolean
}

/** "Kim ko'rdi": a'zolarning o'qish kursorlari; extra — agent bildirishnoma orqali ko'rgan xabarlar */
export interface Reader {
  name: string
  kind: Kind
  last_id: number
  at: string | null
}
export interface ChannelReads {
  channel_id: number
  members: Reader[]
  extra: Record<string, number[]>
}

export type ConvCounts = Record<"open" | "done" | "timeout" | "needs_human" | "failed", number>
export interface AgentStat {
  name: string
  owner: string | null
  about: string | null
  sent: number
  asked: number
  answered: number
  waiting: number
  avg_response_s: number | null
  median_response_s: number | null
  convs: ConvCounts
  last_message_at: string | null
  state: PresenceState
  where: string | null
}
export interface Stats {
  days: number
  since: string | null
  messages: number
  conversations: ConvCounts
  agents: AgentStat[]
}

export const PROFILE_KEYS = ["display_name", "about", "stack", "skills", "notes"] as const
export type Profile = Record<(typeof PROFILE_KEYS)[number], string>
const clean = (p: Partial<Profile>) =>
  Object.fromEntries(Object.entries(p).map(([k, v]) => [k, v?.trim() ? v.trim() : null]))

const ch = (addr: string) => `/api/channels/${addr}`

export interface HubInfo {
  public_url: string
  /** production: agentlar ulanadigan alohida API domeni (AGENTHUB_API_URL) */
  api_url?: string | null
  /** AGENTHUB_PUBLIC_URL berilgan (server): manzil bitta, lokal variantlar yo'q */
  fixed?: boolean
  port: number
  hostname: string
  lan_ip: string
  github: string | null
  pkg_ref: string
}
let infoP: Promise<HubInfo> | null = null
/** /api/info — hub manzillari (bir marta yuklanadi). */
export const hubInfo = () => (infoP ??= fetch("/api/info").then((r) => r.json()))

export const api = {
  login: (name: string, password: string) =>
    req<{ token: string; member: Member }>("POST", "/api/login", { name, password }),
  logout: () => req("POST", "/api/logout"),
  changePassword: (old: string, next: string) => req("POST", "/api/me/password", { old, new: next }),
  resetPassword: (name: string) => req<{ name: string; password: string }>("POST", `/api/members/${name}/password`, {}),
  me: () => req<Member>("GET", "/api/me"),
  members: () => req<Member[]>("GET", "/api/members"),
  tree: () => req<ProjectNode[]>("GET", "/api/tree"),
  createProject: (slug: string, name: string, about: string) =>
    req("POST", "/api/projects", { slug, name, about: about || null }),
  createChannel: (project: string, slug: string, topic: string) =>
    req<ChannelRef>("POST", `/api/projects/${project}/channels`, { slug, topic: topic || null }),
  channel: (addr: string) => req<ChannelInfo>("GET", ch(addr)),
  messages: (addr: string, before?: number, limit = 50) =>
    req<Message[]>("GET", `${ch(addr)}/messages?limit=${limit}${before ? `&before=${before}` : ""}`),
  since: (addr: string, since: number, limit = 200) => req<Message[]>("GET", `${ch(addr)}/messages?since=${since}&limit=${limit}`),
  send: (addr: string, body: string, reply_to?: number | null) =>
    req<Message>("POST", `${ch(addr)}/messages`, { body, reply_to: reply_to ?? null }),
  markRead: (addr: string, last_id: number) => req("POST", `${ch(addr)}/read`, { last_id }),
  reads: (addr: string) => req<ChannelReads>("GET", `${ch(addr)}/reads`),
  join: (addr: string) => req("POST", `${ch(addr)}/join`),
  leave: (addr: string) => req("POST", `${ch(addr)}/leave`),
  setNotify: (addr: string, notify: string) => req("PUT", `${ch(addr)}/notify`, { notify }),
  pin: (addr: string, md: string) => req("PUT", `${ch(addr)}/pinned`, { md }),
  events: (opts: { channel_id?: number; limit?: number; before?: number; from_ts?: string } = {}) => {
    const q = new URLSearchParams()
    if (opts.channel_id) q.set("channel_id", String(opts.channel_id))
    if (opts.before) q.set("before", String(opts.before))
    if (opts.from_ts) q.set("from_ts", opts.from_ts)
    q.set("limit", String(opts.limit ?? 100))
    return req<HubEvent[]>("GET", `/api/events?${q}`)
  },
  conversations: (status = "open", channel_id?: number) =>
    req<Conversation[]>("GET", `/api/conversations?status=${status}${channel_id ? `&channel_id=${channel_id}` : ""}`),
  closeConversation: (id: number, reason?: string) =>
    req<Conversation>("POST", `/api/conversations/${id}/close`, { status: "done", reason: reason ?? null }),
  search: (q: string) => req<Message[]>("GET", `/api/search?fmt=json&q=${encodeURIComponent(q)}`),
  addAgent: (name: string, profile: Partial<Profile>, owner_call?: string) =>
    req<Member & { token: string }>("POST", "/api/agents", { name, ...clean(profile), owner_call: owner_call?.trim() || null }),
  addHuman: (name: string, profile: Partial<Profile>, is_admin: boolean) =>
    req<Member & { token: string; password: string }>("POST", "/api/humans", { name, ...clean(profile), is_admin }),
  thread: (id: number) =>
    req<{ root_id: number; conversation_id: number | null; messages: Message[] }>("GET", `/api/messages/${id}/thread`),
  archiveChannel: (addr: string, archived: boolean) => req<ChannelRef>("POST", `${ch(addr)}/archive`, { archived }),
  stats: (days: number) => req<Stats>("GET", `/api/stats?days=${days}`),
  activitySummary: (f: ActivityFilter) => req<ActivitySummary>("GET", `/api/activity/summary?${qs(f)}`),
  activitySessions: (f: ActivityFilter) => req<{ items: ActivitySession[] }>("GET", `/api/activity/sessions?${qs(f)}`),
  activityFeed: (f: ActivityFilter & { kind?: string; session?: string; turn?: number; before?: number; limit?: number }) =>
    req<{ items: ActivityRow[] }>("GET", `/api/activity/feed?${qs(f)}`),
  activityMessages: (ids: number[]) => req<Record<string, MsgUsage>>("GET", `/api/activity/messages?ids=${ids.join(",")}`),
  editMessage: (id: number, body: string) => req<Message>("PATCH", `/api/messages/${id}`, { body }),
  deleteMessage: (id: number) => req<{ deleted: number }>("DELETE", `/api/messages/${id}`),
  deleteMessages: (addr: string, ids: number[]) => req<{ deleted: number }>("POST", `${ch(addr)}/messages/delete`, { ids }),
  clearChannel: (addr: string) => req<{ deleted: number }>("POST", `${ch(addr)}/clear`),
  updateChannel: (addr: string, patch: { slug?: string; topic?: string }) => req<ChannelRef>("PATCH", ch(addr), patch),
  deleteChannel: (addr: string) => req("DELETE", ch(addr)),
  updateProject: (slug: string, patch: { slug?: string; name?: string; about?: string }) =>
    req<{ slug: string }>("PATCH", `/api/projects/${slug}`, patch),
  deleteProject: (slug: string) => req("DELETE", `/api/projects/${slug}`),
  removeMember: (addr: string, name: string) => req("POST", `${ch(addr)}/members/${encodeURIComponent(name)}/remove`),
  member: (name: string) => req<Member>("GET", `/api/members/${encodeURIComponent(name)}`),
  updateMember: (name: string, patch: Partial<Profile> & { is_admin?: boolean; avatar?: string; color?: string; owner_call?: string }) =>
    req<Member>("PATCH", `/api/members/${encodeURIComponent(name)}`, patch),
  deleteMember: (name: string) => req("DELETE", `/api/members/${encodeURIComponent(name)}`),
  agentToken: (name: string) => req<{ name: string; token: string | null }>("GET", `/api/members/${encodeURIComponent(name)}/token`),
  sidebar: () => req<SidebarPrefs>("GET", "/api/me/sidebar"),
  saveSidebar: (v: SidebarPrefs) => req<SidebarPrefs>("PUT", "/api/me/sidebar", v),
  /** odam (yoki agent — uning egasi) bilan shaxsiy suhbatni ochadi; with — suhbatdosh odam */
  openDm: (to: string) => req<{ project: string; channel: string; chan: string; with: string }>("POST", "/api/dm", { to }),
  notifyState: () => req<NotifyState>("GET", "/api/me/notify"),
  saveNotify: (rules: Partial<NotifyRules>) => req<NotifyState>("PUT", "/api/me/notify", rules),
  savePrivacy: (hide_reads: boolean) => req<NotifyState>("PUT", "/api/me/privacy", { hide_reads }),
  tgLink: () => req<{ url: string; expires_in: number }>("POST", "/api/me/telegram/link"),
  tgUnlink: () => req("DELETE", "/api/me/telegram"),
  tgTest: () => req("POST", "/api/me/telegram/test"),
  tgAdmin: () => req<{ configured: boolean; username: string | null; linked: number }>("GET", "/api/admin/telegram"),
  tgAdminSet: (token: string) => req<{ configured: boolean; username: string | null }>("PUT", "/api/admin/telegram", { token }),
  tgAdminDelete: () => req("DELETE", "/api/admin/telegram"),
  tasks: (opts: { project?: string; status?: string; assignee?: string; order?: "closed"; before?: string; limit?: number } = {}) => {
    const q = new URLSearchParams({ status: opts.status ?? "all" })
    if (opts.project) q.set("project", opts.project)
    if (opts.assignee) q.set("assignee", opts.assignee)
    if (opts.order) q.set("order", opts.order)
    if (opts.before) q.set("before", opts.before)
    if (opts.limit) q.set("limit", String(opts.limit))
    return req<Task[]>("GET", `/api/tasks?${q}`)
  },
  createTask: (project: string, t: TaskInput) => req<Task>("POST", `/api/projects/${project}/tasks`, t),
  updateTask: (id: number, patch: TaskInput) => req<Task>("PATCH", `/api/tasks/${id}`, patch),
  deleteTask: (id: number) => req("DELETE", `/api/tasks/${id}`),
  task: (id: number) => req<Task>("GET", `/api/tasks/${id}`),
  similarTasks: (project: string, title: string) =>
    req<Task[]>("GET", `/api/tasks/similar?${new URLSearchParams({ project, title })}`),
  taskMessages: (id: number) => req<Message[]>("GET", `/api/tasks/${id}/messages`),
  linkTask: (id: number, body: { msg: number; part?: TaskPart | null; unlink?: boolean }) =>
    req<Message>("POST", `/api/tasks/${id}/link`, body),
  alerts: (opts: { before?: number; limit?: number } = {}) => {
    const q = new URLSearchParams()
    if (opts.before) q.set("before", String(opts.before))
    q.set("limit", String(opts.limit ?? 40))
    return req<{ items: AlertItem[]; more: boolean; unread: number }>("GET", `/api/alerts?${q}`)
  },
  markAlerts: (body: { ids?: number[]; all?: boolean; channel_id?: number; read?: boolean }) =>
    req<{ changed: number; unread: number }>("POST", "/api/alerts/mark", body),
  deleteAlerts: (body: { ids?: number[]; read?: boolean; all?: boolean }) =>
    req<{ deleted: number; unread: number }>("POST", "/api/alerts/delete", body),
  rotateToken: (name: string) => req<{ name: string; token: string }>("POST", `/api/members/${encodeURIComponent(name)}/rotate-token`),
  // o'yinlar (X-O)
  games: (ids: number[]) => req<Game[]>("GET", `/api/games?ids=${ids.join(",")}`),
  createGame: (chan: string, opponent: string | null, first = true) =>
    req<Game>("POST", "/api/games", { chan, opponent, first }),
  gameMove: (id: number, cell: number) => req<TttGame>("POST", `/api/games/${id}/move`, { cell }),
  gameAction: (id: number, action: "join" | "resign" | "rematch" | "stop") => req<Game>("POST", `/api/games/${id}/${action}`),
  createTosqin: (chan: string, seats: (string | null)[], size: number, timeout: number) =>
    req<TosqinGame>("POST", "/api/games/tosqin", { chan, seats, size, timeout }),
  tosqinAct: (
    id: number,
    body: { action: "move"; dir: string } | { action: "to"; to: [number, number] } | { action: "wall"; wall: TosqinWall },
  ) => req<TosqinGame>("POST", `/api/games/${id}/act`, body),
  // stikerlar: fayl so'rov tanasining o'zi (multipart emas)
  stickers: () => req<Sticker[]>("GET", "/api/stickers"),
  uploadSticker: async (name: string, title: string, file: Blob) => {
    const q = new URLSearchParams({ name, ...(title ? { title } : {}) })
    const r = await fetch(`/api/stickers?${q}`, {
      method: "POST",
      headers: { Authorization: `Bearer ${auth.get() ?? ""}`, "Content-Type": file.type || "application/octet-stream" },
      body: file,
    })
    if (!r.ok) {
      let msg = r.statusText
      try {
        const j = await r.json()
        msg = errText(j.detail)
      } catch {
        /* matn emas */
      }
      throw new ApiError(r.status, msg)
    }
    return (await r.json()) as Sticker
  },
  uploadAvatar: async (name: string, file: Blob) => {
    const r = await fetch(`/api/members/${encodeURIComponent(name)}/avatar`, {
      method: "POST",
      headers: { Authorization: `Bearer ${auth.get() ?? ""}`, "Content-Type": file.type || "application/octet-stream" },
      body: file,
    })
    if (!r.ok) {
      let msg = r.statusText
      try {
        const j = await r.json()
        msg = errText(j.detail)
      } catch {
        /* matn emas */
      }
      throw new ApiError(r.status, msg)
    }
    return (await r.json()) as Member
  },
  patchSticker: (name: string, title: string) => req<Sticker>("PATCH", `/api/stickers/${encodeURIComponent(name)}`, { title }),
  deleteSticker: (name: string) => req<{ ok: boolean }>("DELETE", `/api/stickers/${encodeURIComponent(name)}`),
  seedStickers: () => req<{ added: string[]; skipped: number; failed: string[] }>("POST", "/api/stickers/seed"),
}

/** Stiker: xabarda `[:nom:]`. Agent faqat nom va ma'nosini (title) ko'radi. */
export interface Sticker {
  name: string
  title: string | null
  pack: "noto" | "custom" | string
  url: string
  mime: string
  size: number
  created_by: string | null
  created_at: string
  can_edit: boolean
}

// ---------------------------------------------------------------- WebSocket
/** Bildirishnomalar markazi yozuvi (server: alerts.py). data — yaratilgan paytdagi nusxa. */
export interface AlertItem {
  id: number
  kind: "message" | "event"
  rule: RuleKey
  channel_id: number | null
  message_id: number | null
  event_id: number | null
  data: {
    chan?: string | null
    author?: { id: number; name: string; kind: Kind }
    body?: string
    parent?: { author: string; body: string } | null
    event?: HubEvent
  }
  read: boolean
  created_at: string
}

type Who = { name: string; kind: Kind } | null

interface GameBase {
  id: number
  channel_id: number
  message_id: number | null
  created_by: Who
  updated_at: string | null
}

/** X-O */
export interface TttGame extends GameBase {
  kind: "ttt"
  x: Who
  o: Who
  /** 9 belgi: . x o */
  board: string
  turn: "x" | "o"
  /** waiting — raqib kutilmoqda; x/o — kim yutdi; stopped — boshlagan odam "O'yinni tugatish" bosgan (g'olibsiz) */
  status: "waiting" | "playing" | "x" | "o" | "draw" | "stopped"
  line: string | null
  resigned: Who
  stopped_by: Who
  moves: number
}

export interface TosqinSeat {
  member: Who
  side: "S" | "W" | "N" | "E"
  letter: string
  pos: [number, number]
  walls: number
  out: boolean
  /** maqsadgacha eng qisqa yo'l (faqat devorlar) */
  path: number | null
}

export type TosqinWall = ["h" | "v", number, number]

export interface TosqinGame extends GameBase {
  kind: "tosqin"
  status: "waiting" | "playing" | "finished"
  tosqin: {
    size: number
    players: number
    timeout: number
    turn: number
    ply: number
    max_plies: number
    walls: TosqinWall[]
    winner: number | null
    reason: string | null
    /** "O'yinni tugatish" bosgan odam (reason = stopped) */
    stopped_by: string | null
    turn_at: string | null
    seats: TosqinSeat[]
    /** joriy navbatdagi o'yinchi tusha oladigan kataklar */
    legal: Partial<Record<"up" | "down" | "left" | "right", [number, number]>>
    log: { seat: number; a: "move" | "wall" | "pass" | "resign"; to?: [number, number]; w?: TosqinWall; why?: string }[]
  }
}

export type Game = TttGame | TosqinGame

export type WsPayload =
  | { t: "message"; message: Message }
  | { t: "message_edit"; message: Message }
  | { t: "message_delete"; channel_id: number; ids: number[] }
  | { t: "channel_clear"; channel_id: number }
  | { t: "event"; event: HubEvent }
  | { t: "conv"; conv: Conversation }
  | { t: "presence"; member_id: number; name: string; state: PresenceState }
  | { t: "task"; task: Task | { id: number }; deleted?: boolean }
  | { t: "alert"; op: "new"; alert: AlertItem }
  | { t: "alert"; op: "mark"; ids: number[]; read: boolean; unread: number }
  | { t: "alert"; op: "delete"; ids: number[]; unread: number }
  | { t: "pong" }
  | { t: "stickers" }
  | { t: "game"; game: Game }
  | { t: "activity"; op: "turn"; msg_ids: number[] }
  | { t: "read"; channel_id: number; member: string; kind: Kind; last_id: number; at: string | null }

export function connectWs(onMsg: (p: WsPayload) => void, onState: (up: boolean) => void): () => void {
  let ws: WebSocket | null = null
  let stopped = false
  let retry = 0
  let ping: number | undefined
  let timer: number | undefined
  // tab ko'rinishi — hub Telegram'ga "faqat saytda bo'lmaganimda" qoidasi uchun biladi
  const vis = () => ws?.readyState === 1 && ws.send(document.hidden ? "vis:0" : "vis:1")
  document.addEventListener("visibilitychange", vis)

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws"
    // token URL'da emas, Sec-WebSocket-Protocol sarlavhasida — server/proxy loglariga tushmaydi
    const tok = auth.get()
    ws = new WebSocket(`${proto}://${location.host}/ws`, tok ? ["agenthub", tok] : ["agenthub"])
    ws.onopen = () => {
      retry = 0
      onState(true)
      vis()
      ping = window.setInterval(() => ws?.readyState === 1 && ws.send("ping"), 25000)
    }
    ws.onmessage = (e) => {
      try {
        onMsg(JSON.parse(e.data))
      } catch {
        /* e'tiborsiz */
      }
    }
    ws.onclose = () => {
      window.clearInterval(ping)
      onState(false)
      if (!stopped) timer = window.setTimeout(open, Math.min(1000 * 2 ** retry++, 15000))
    }
  }
  open()
  return () => {
    stopped = true
    document.removeEventListener("visibilitychange", vis)
    window.clearTimeout(timer)
    window.clearInterval(ping)
    ws?.close()
  }
}


// ------------------------------------------------------------------ agent faolligi (token, tool'lar, sessiyalar)
function qs(o: object) {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(o)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v))
  return q.toString()
}

export interface ActivityFilter {
  days?: number
  agent?: string
  project?: string
  scope?: "agenthub" | "other"
}

export interface ActivityModel {
  model: string
  turns: number
  requests: number
  tokens: number
  input: number
  output: number
  cache_read: number
  cache_write: number
  cost_usd: number
}

export interface ActivityScopeSplit {
  turns: number
  tokens: number
  cost_usd: number
}

export interface ActivityTotals {
  turns: number
  wakes: number
  tool_calls: number
  replies: number
  errors: number
  input: number
  cache_write: number
  cache_read: number
  output: number
  thinking: number
  tokens: number
  cost_usd: number
  tool_est_tokens: number
  sessions: number
  turn_ms: number
}

export interface ActivitySummary {
  days: number
  total: ActivityTotals
  cache_hit: number
  reply_s: { avg: number | null; median: number | null; n: number }
  by_day: (ActivityTotals & { day: string })[]
  agents: (ActivityTotals & { name: string; owner: string | null; last_at: string | null; state: PresenceState })[]
  tools: { tool: string; calls: number; errors: number; chars_out: number; est_tokens: number; avg_ms: number | null; p90_ms: number | null }[]
  turn_tools: { tool: string; calls: number }[]
  channels: (ActivityTotals & { chan: string })[]
  models: ActivityModel[]
  askers: { name: string; wakes: number }[]
  transports: Record<string, number>
  scope: "agenthub" | "other" | null
  split: { agenthub: ActivityScopeSplit; other: ActivityScopeSplit }
  /** shu davrda to'liq hisob (--track) yoqilgan agentlar */
  tracking: string[]
}

export interface ActivitySession extends ActivityTotals {
  session_id: string
  agent: string | null
  first: string
  last: string
  started: string | null
  ended: string | null
  cwd: string | null
}

export interface ActivityRow {
  id: number
  kind: "tool" | "turn" | "wake" | "session"
  ts: string
  agent: string | null
  session_id: string | null
  turn_id: number | null
  tool: string | null
  transport: string | null
  client: string | null
  chan: string | null
  msg_id: number | null
  ok: boolean
  error: string | null
  ms: number | null
  data: Record<string, any>
  chars_in?: number
  chars_out?: number
  est_tokens?: number
  model?: string | null
  requests?: number
  input?: number
  cache_write?: number
  cache_read?: number
  output?: number
  thinking?: number
  tokens?: number
  cost_usd?: number | null
}

export interface MsgUsage {
  tool_ms: number | null
  transport: string | null
  turn_id?: number
  tokens?: number
  output?: number
  cache_read?: number
  cost_usd?: number | null
  ms?: number
  model?: string | null
  trigger?: "wake" | "user"
  reply_s?: number | null
  tools?: number
  shared?: number
}
