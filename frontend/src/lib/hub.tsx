// Ilova holati: a'zolar, kanallar daraxti, xabarlar, hodisalar, suhbatlar, real-time.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"
import {
  api,
  connectWs,
  type Conversation,
  type HubEvent,
  type Member,
  type Message,
  type ProjectNode,
  type WsPayload,
} from "./api"
import { eventText } from "./events"
import { prefs } from "./prefs"

interface Typing {
  name: string
  until: number
}

interface HubState {
  me: Member
  members: Record<string, Member>
  tree: ProjectNode[]
  connected: boolean
  messages: Record<number, Message[]>
  events: HubEvent[]
  convs: Record<number, Conversation>
  typing: Record<string, Typing[]>
  current: string | null
  setCurrent: (addr: string | null) => void
  loadChannel: (addr: string, channelId: number) => Promise<void>
  loadOlder: (addr: string, channelId: number) => Promise<boolean>
  refreshTree: () => Promise<void>
  refreshMembers: () => Promise<void>
  markRead: (addr: string, channelId: number, lastId: number) => void
  addEvents: (evs: HubEvent[]) => void
}

const Ctx = createContext<HubState | null>(null)

export function useHub() {
  const c = useContext(Ctx)
  if (!c) throw new Error("HubProvider yo'q")
  return c
}

const notifyBrowser = (title: string, body: string) => {
  try {
    if ("Notification" in window && Notification.permission === "granted" && document.hidden) {
      new Notification(title, { body, tag: title + body })
    }
  } catch {
    /* qo'llab-quvvatlanmaydi */
  }
}

function readHash(): string | null {
  const h = decodeURIComponent(location.hash.replace(/^#\/?/, "")).split("?")[0]
  return h.includes("/") ? h : null
}

export function HubProvider({ me, children }: { me: Member; children: ReactNode }) {
  const [members, setMembers] = useState<Record<string, Member>>({})
  const [tree, setTree] = useState<ProjectNode[]>([])
  const [connected, setConnected] = useState(false)
  const [messages, setMessages] = useState<Record<number, Message[]>>({})
  const [events, setEvents] = useState<HubEvent[]>([])
  const [convs, setConvs] = useState<Record<number, Conversation>>({})
  const [typing, setTyping] = useState<Record<string, Typing[]>>({})
  const [current, setCurrentState] = useState<string | null>(readHash())

  const state = useRef({ messages, tree, current })
  state.current = { messages, tree, current }

  const setCurrent = useCallback((addr: string | null) => {
    setCurrentState(addr)
    if (addr) history.replaceState(null, "", `#/${addr}`)
  }, [])

  useEffect(() => {
    const on = () => setCurrentState(readHash())
    window.addEventListener("hashchange", on)
    return () => window.removeEventListener("hashchange", on)
  }, [])

  const refreshTree = useCallback(async () => setTree(await api.tree()), [])
  const refreshMembers = useCallback(async () => {
    const list = await api.members()
    setMembers(Object.fromEntries(list.map((m) => [m.name, m])))
  }, [])

  const addEvents = useCallback((evs: HubEvent[]) => {
    setEvents((prev) => {
      const ids = new Set(prev.map((e) => e.id))
      return [...prev, ...evs.filter((e) => !ids.has(e.id))].sort((a, b) => a.id - b.id).slice(-1000)
    })
  }, [])

  const mergeMessages = useCallback((channelId: number, list: Message[]) => {
    setMessages((prev) => {
      const cur = prev[channelId] ?? []
      const byId = new Map(cur.map((m) => [m.id, m]))
      list.forEach((m) => byId.set(m.id, m))
      return { ...prev, [channelId]: [...byId.values()].sort((a, b) => a.id - b.id) }
    })
  }, [])

  const loadChannel = useCallback(
    async (addr: string, channelId: number) => {
      const have = state.current.messages[channelId]
      if (have?.length) {
        mergeMessages(channelId, await api.since(addr, have[have.length - 1].id))
      } else {
        mergeMessages(channelId, await api.messages(addr))
        addEvents(await api.events({ channel_id: channelId, limit: 200 }))
      }
    },
    [mergeMessages, addEvents],
  )

  const loadOlder = useCallback(
    async (addr: string, channelId: number) => {
      const have = state.current.messages[channelId] ?? []
      if (!have.length) return false
      const older = await api.messages(addr, have[0].id)
      mergeMessages(channelId, older)
      if (older.length)
        addEvents(await api.events({ channel_id: channelId, limit: 200, before: undefined }))
      return older.length > 0
    },
    [mergeMessages, addEvents],
  )

  const markRead = useCallback((addr: string, channelId: number, lastId: number) => {
    setTree((t) =>
      t.map((p) => ({
        ...p,
        channels: p.channels.map((c) => (c.id === channelId ? { ...c, unread: 0, mentions: 0, joined: true } : c)),
      })),
    )
    api.markRead(addr, lastId).catch(() => {})
  }, [])

  // ---------------------------------------------------------------- real-time
  const onWs = useCallback(
    (p: WsPayload) => {
      if (p.t === "message") {
        const m = p.message
        mergeMessages(m.channel_id, [m])
        setTyping((t) => ({ ...t, [m.chan]: (t[m.chan] ?? []).filter((x) => x.name !== m.author.name) }))
        const mine = m.author.id === me.id
        const isCurrent = state.current.current === m.chan && !document.hidden
        if (!mine) {
          setTree((t) =>
            t.map((pr) => ({
              ...pr,
              channels: pr.channels.map((c) =>
                c.id === m.channel_id
                  ? {
                      ...c,
                      last_id: m.id,
                      unread: isCurrent || !c.joined ? c.unread : c.unread + 1,
                      mentions: !isCurrent && m.mentions.includes(me.name) ? c.mentions + 1 : c.mentions,
                    }
                  : c,
              ),
            })),
          )
          if (m.mentions.includes(me.name)) {
            const who = m.author.name
            if (!isCurrent) toast(`${who} sizni belgiladi`, { description: `#${m.chan}: ${m.body.slice(0, 120)}` })
            notifyBrowser(`${who} → #${m.chan}`, m.body.slice(0, 200))
          }
        }
      } else if (p.t === "event") {
        const e = p.event
        addEvents([e])
        if (e.type === "agent.working" && e.data.where && e.actor) {
          setTyping((t) => ({
            ...t,
            [e.data.where]: [
              ...(t[e.data.where] ?? []).filter((x) => x.name !== e.actor),
              { name: e.actor!, until: Date.now() + 5 * 60_000 },
            ],
          }))
        }
        if (["project.created", "channel.created"].includes(e.type)) refreshTree()
        if (e.type === "member.created") refreshMembers()
        const important = ["conv.needs_human", "conv.failed", "agent.limit", "agent.blocked"].includes(e.type)
        if (important && prefs.wants(e, state.current.tree, me)) {
          const { text } = eventText(e)
          const fn = e.type === "conv.needs_human" ? toast.warning : toast.error
          fn(text)
          notifyBrowser("AgentHub", text)
        }
      } else if (p.t === "conv") {
        setConvs((c) => ({ ...c, [p.conv.id]: p.conv }))
      } else if (p.t === "presence") {
        setMembers((ms) =>
          ms[p.name] ? { ...ms, [p.name]: { ...ms[p.name], state: p.state, where: p.where } } : ms,
        )
        if (p.state !== "answering") {
          setTyping((t) => {
            const out: Record<string, Typing[]> = {}
            for (const [k, v] of Object.entries(t)) out[k] = v.filter((x) => x.name !== p.name)
            return out
          })
        }
      }
    },
    [me, mergeMessages, addEvents, refreshTree, refreshMembers],
  )

  const resync = useCallback(async () => {
    await Promise.all([refreshTree(), refreshMembers()])
    const open = await api.conversations("open")
    const recent = await api.conversations("all")
    setConvs(Object.fromEntries([...recent, ...open].map((c) => [c.id, c])))
    addEvents(await api.events({ limit: 150 }))
    // uzilish paytida o'tkazib yuborilgan xabarlar: since=last_id
    const t = state.current.tree
    for (const [cid, list] of Object.entries(state.current.messages)) {
      const c = t.flatMap((p) => p.channels).find((x) => x.id === Number(cid))
      if (c && list.length) mergeMessages(c.id, await api.since(c.addr, list[list.length - 1].id))
    }
  }, [refreshTree, refreshMembers, addEvents, mergeMessages])

  useEffect(() => {
    let first = true
    return connectWs(onWs, (up) => {
      setConnected(up)
      if (up) {
        resync().catch(() => {})
        if (!first) toast.success("Qayta ulandi")
        first = false
      }
    })
  }, [onWs, resync])

  // eskirgan typing'larni tozalash
  useEffect(() => {
    const t = setInterval(() => {
      const now = Date.now()
      setTyping((ty) => {
        let changed = false
        const out: Record<string, Typing[]> = {}
        for (const [k, v] of Object.entries(ty)) {
          out[k] = v.filter((x) => x.until > now)
          if (out[k].length !== v.length) changed = true
        }
        return changed ? out : ty
      })
    }, 10_000)
    return () => clearInterval(t)
  }, [])

  const value = useMemo<HubState>(
    () => ({
      me,
      members,
      tree,
      connected,
      messages,
      events,
      convs,
      typing,
      current,
      setCurrent,
      loadChannel,
      loadOlder,
      refreshTree,
      refreshMembers,
      markRead,
      addEvents,
    }),
    [me, members, tree, connected, messages, events, convs, typing, current, setCurrent, loadChannel, loadOlder,
     refreshTree, refreshMembers, markRead, addEvents],
  )
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}
