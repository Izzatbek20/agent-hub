// REST + WebSocket klient
export type Kind = "human" | "agent"
export type PresenceState = "offline" | "idle" | "working" | "answering"

export interface Member {
  id: number
  name: string
  kind: Kind
  owner: string | null
  repo: string | null
  about: string | null
  is_admin: boolean
  has_password?: boolean
  state: PresenceState
  where: string | null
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
}

export interface ProjectNode {
  id: number
  slug: string
  name: string
  about: string | null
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

export interface ChannelInfo extends ChannelRef {
  pinned_md: string | null
  project_name: string
  project_about: string | null
  notify: "all" | "mention" | "none" | null
  last_read_id: number
  members: (Pick<Member, "id" | "name" | "kind" | "about" | "state" | "where"> & { notify: string })[]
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
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail)
    } catch {
      /* matn emas */
    }
    throw new ApiError(r.status, msg)
  }
  const ct = r.headers.get("content-type") ?? ""
  return (ct.includes("json") ? r.json() : r.text()) as Promise<T>
}

const ch = (addr: string) => `/api/channels/${addr}`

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
  since: (addr: string, since: number) => req<Message[]>("GET", `${ch(addr)}/messages?since=${since}&limit=200`),
  send: (addr: string, body: string, reply_to?: number | null) =>
    req<Message>("POST", `${ch(addr)}/messages`, { body, reply_to: reply_to ?? null }),
  markRead: (addr: string, last_id: number) => req("POST", `${ch(addr)}/read`, { last_id }),
  join: (addr: string) => req("POST", `${ch(addr)}/join`),
  leave: (addr: string) => req("POST", `${ch(addr)}/leave`),
  setNotify: (addr: string, notify: string) => req("PUT", `${ch(addr)}/notify`, { notify }),
  pin: (addr: string, md: string) => req("PUT", `${ch(addr)}/pinned`, { md }),
  message: (id: number) => req<Message>("GET", `/api/messages/${id}?fmt=json`),
  events: (opts: { channel_id?: number; limit?: number; before?: number } = {}) => {
    const q = new URLSearchParams()
    if (opts.channel_id) q.set("channel_id", String(opts.channel_id))
    if (opts.before) q.set("before", String(opts.before))
    q.set("limit", String(opts.limit ?? 100))
    return req<HubEvent[]>("GET", `/api/events?${q}`)
  },
  conversations: (status = "open", channel_id?: number) =>
    req<Conversation[]>("GET", `/api/conversations?status=${status}${channel_id ? `&channel_id=${channel_id}` : ""}`),
  closeConversation: (id: number, reason?: string) =>
    req<Conversation>("POST", `/api/conversations/${id}/close`, { status: "done", reason: reason ?? null }),
  search: (q: string) => req<Message[]>("GET", `/api/search?fmt=json&q=${encodeURIComponent(q)}`),
  addAgent: (name: string, repo: string, about: string) =>
    req<Member & { token: string }>("POST", "/api/agents", { name, repo: repo || null, about: about || null }),
  addHuman: (name: string, about: string, is_admin: boolean) =>
    req<Member & { token: string; password: string }>("POST", "/api/humans", { name, about: about || null, is_admin }),
}

// ---------------------------------------------------------------- WebSocket
export type WsPayload =
  | { t: "message"; message: Message }
  | { t: "event"; event: HubEvent }
  | { t: "conv"; conv: Conversation }
  | { t: "presence"; member_id: number; name: string; state: PresenceState; where: string | null }
  | { t: "pong" }

export function connectWs(onMsg: (p: WsPayload) => void, onState: (up: boolean) => void): () => void {
  let ws: WebSocket | null = null
  let stopped = false
  let retry = 0
  let ping: number | undefined
  let timer: number | undefined

  const open = () => {
    const proto = location.protocol === "https:" ? "wss" : "ws"
    ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(auth.get() ?? "")}`)
    ws.onopen = () => {
      retry = 0
      onState(true)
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
    window.clearTimeout(timer)
    window.clearInterval(ping)
    ws?.close()
  }
}
