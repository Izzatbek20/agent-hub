// Ilova holati: a'zolar, kanallar daraxti, xabarlar, hodisalar, suhbatlar, real-time.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { notifyBrowser, plain, toastEvent, toastMessage } from "@/components/Notify"
import {
  api,
  connectWs,
  type Conversation,
  type HubEvent,
  type Member,
  type Message,
  type ProjectNode,
  type Task,
  type WsPayload,
} from "./api"
import { alertsOnWs, loadAlerts } from "./alerts"
import { stickersOnWs } from "./stickers"
import { gamesOnWs } from "./games"
import { readsOnWs } from "./reads"
import { eventText } from "./events"
import { eventWanted, messageReason, PHRASE, setRules } from "./notify"

interface HubState {
  me: Member
  members: Record<string, Member>
  tree: ProjectNode[]
  connected: boolean
  messages: Record<number, Message[]>
  events: HubEvent[]
  convs: Record<number, Conversation>
  /** ochiq tasklar (todo/doing/review) — sidebar sonlari uchun */
  openTasks: Task[]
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

const KEEP_MESSAGES = 200   // kanalda xotirada qoladigan xabarlar (ochiq kanaldan tashqari)
const SINCE_LIMIT = 200     // api.since limiti: shuncha kelsa — oradagi xabarlar ko'proq, kanal qayta yuklanadi
const MAX_EVENTS = 3000
/** A'zo nomlari (bo'shliq bilan) — faqat nomlar o'zgarganda yangilanadi, Markdown mention'larni shu bilan tekshiradi. */
export const NamesCtx = createContext<string>("")

/** Provider'siz joylarda (login sahifasi) ham ishlaydi — null qaytaradi. */
export function useHubMaybe() {
  return useContext(Ctx)
}

export function useHub() {
  const c = useContext(Ctx)
  if (!c) throw new Error("HubProvider yo'q")
  return c
}


function readHash(): string | null {
  const h = decodeURIComponent(location.hash.replace(/^#\/?/, "")).split("?")[0]
  return h.includes("/") || h === "~tasks" || h === "~activity" ? h : null    // "~tasks" — barcha tasklar, "~activity" — agent faolligi
}

export function HubProvider({ me, children }: { me: Member; children: ReactNode }) {
  const [members, setMembers] = useState<Record<string, Member>>({})
  const [tree, setTree] = useState<ProjectNode[]>([])
  const [connected, setConnected] = useState(false)
  const [messages, setMessages] = useState<Record<number, Message[]>>({})
  const [events, setEvents] = useState<HubEvent[]>([])
  const [convs, setConvs] = useState<Record<number, Conversation>>({})
  const [openTasks, setOpenTasks] = useState<Task[]>([])
  const [current, setCurrentState] = useState<string | null>(readHash())

  const state = useRef({ messages, events, tree, current, members })
  state.current = { messages, events, tree, current, members }
  // ochiq kanal: faqat undagi xabarlar xotirada cheklanmaydi (foydalanuvchi "Oldingi xabarlar"ni bosgan bo'lishi mumkin)
  const activeChannel = useRef<number | null>(null)

  const setCurrent = useCallback((addr: string | null) => {
    setCurrentState(addr)
    history.replaceState(null, "", addr ? `#/${addr}` : location.pathname)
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
      return [...prev, ...evs.filter((e) => !ids.has(e.id))].sort((a, b) => a.id - b.id).slice(-MAX_EVENTS)
    })
  }, [])

  // kanal xotirasini oxirgi KEEP_MESSAGES taga qisqartirish (eski hodisalar MessageList'da baribir ko'rinmaydi)
  const trimChannel = useCallback((channelId: number) => {
    setMessages((prev) => {
      const cur = prev[channelId]
      return cur && cur.length > KEEP_MESSAGES ? { ...prev, [channelId]: cur.slice(-KEEP_MESSAGES) } : prev
    })
  }, [])

  const mergeMessages = useCallback((channelId: number, list: Message[]) => {
    setMessages((prev) => {
      const cur = prev[channelId] ?? []
      const byId = new Map(cur.map((m) => [m.id, m]))
      list.forEach((m) => byId.set(m.id, m))
      let next = [...byId.values()].sort((a, b) => a.id - b.id)
      // fondagi kanallar (WS orqali xabar kelib turadi) cheksiz o'smasin
      if (channelId !== activeChannel.current && next.length > KEEP_MESSAGES) next = next.slice(-KEEP_MESSAGES)
      return { ...prev, [channelId]: next }
    })
  }, [])

  const loadChannel = useCallback(
    async (addr: string, channelId: number) => {
      activeChannel.current = channelId
      const have = state.current.messages[channelId]
      if (have?.length) {
        const fresh = await api.since(addr, have[have.length - 1].id)
        if (fresh.length < SINCE_LIMIT) {
          mergeMessages(channelId, fresh)
          trimChannel(channelId)                 // qayta kirilganda avval yuklangan eski xabarlar tashlanadi
          return
        }
        // uzoq yo'q bo'lgan: oradagi yangi xabarlar ko'p — teshik qolmasin, kanalni boshidan yuklaymiz
        setMessages((prev) => ({ ...prev, [channelId]: [] }))
        setEvents((prev) => prev.filter((e) => e.channel_id !== channelId))
      }
      mergeMessages(channelId, await api.messages(addr))
      addEvents(await api.events({ channel_id: channelId, limit: 200 }))
    },
    [mergeMessages, addEvents, trimChannel],
  )

  const loadOlder = useCallback(
    async (addr: string, channelId: number) => {
      const have = state.current.messages[channelId] ?? []
      if (!have.length) return false
      const older = await api.messages(addr, have[0].id)
      mergeMessages(channelId, older)
      if (older.length) {
        // shu eski xabarlar oralig'idagi hodisalar: hozir bor eng eski hodisadan oldingilari
        let before: number | undefined
        for (const e of state.current.events) if (e.channel_id === channelId && (before === undefined || e.id < before)) before = e.id
        addEvents(await api.events({ channel_id: channelId, limit: 500, before, from_ts: older[0].created_at }))
      }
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
      stickersOnWs(p)
      gamesOnWs(p)
      readsOnWs(p)
      alertsOnWs(p, (cid) => {
        if (cid == null || document.hidden) return false
        const cur = state.current.tree.flatMap((pr) => pr.channels).find((c) => c.addr === state.current.current)
        return cur?.id === cid
      })
      // taskga bog'langan xabar keldi / bog'i o'zgardi — ochiq task oynasi yangilanadi
      if ((p.t === "message" || p.t === "message_edit") && (p.message.task_id || p.t === "message_edit"))
        window.dispatchEvent(new CustomEvent("ah:task-msg", { detail: p.message }))
      if (p.t === "message") {
        const m = p.message
        mergeMessages(m.channel_id, [m])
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
          // menga tegishli: @mention yoki mening xabarimga javob. Kanalda "O'chiq" bo'lsa — jim.
          const parent = m.reply_to ? state.current.messages[m.channel_id]?.find((x) => x.id === m.reply_to) : undefined
          const reason = messageReason(m, me, state.current.tree, state.current.members, parent)
          if (reason) {
            if (!isCurrent) toastMessage(m, reason)
            notifyBrowser(
              `${m.author.name} ${PHRASE[reason]} · #${m.chan}`,
              plain(m.body, 200),
              m.chan,
              m.id,
            )
          }
        }
      } else if (p.t === "message_edit") {
        mergeMessages(p.message.channel_id, [p.message])
      } else if (p.t === "message_delete") {
        const gone = new Set(p.ids)
        setMessages((prev) =>
          prev[p.channel_id] ? { ...prev, [p.channel_id]: prev[p.channel_id].filter((m) => !gone.has(m.id)) } : prev,
        )
      } else if (p.t === "channel_clear") {
        setMessages((prev) => ({ ...prev, [p.channel_id]: [] }))
        setEvents((prev) => prev.filter((e) => !(e.channel_id === p.channel_id && e.type.startsWith("conv."))))
      } else if (p.t === "event") {
        const e = p.event
        addEvents([e])
        if (["project.created", "channel.created"].includes(e.type)) refreshTree()
        if (["project.updated", "project.deleted", "channel.updated", "channel.deleted", "channel.archived", "channel.unarchived"].includes(e.type)) {
          refreshTree()
          // ochiq kanal qayta nomlansa — yangi manzilga o'tamiz; o'chirilsa — yopamiz
          const cur = state.current.current
          if (cur && e.type === "channel.updated" && e.data.old === cur && e.data.chan !== cur) setCurrent(e.data.chan)
          if (cur && e.type === "channel.deleted" && e.data.chan === cur) setCurrent(null)
          if (cur && e.type === "project.updated" && e.data.old !== e.data.project && cur.startsWith(`${e.data.old}/`))
            setCurrent(`${e.data.project}/${cur.slice(e.data.old.length + 1)}`)
          if (cur && e.type === "project.deleted" && cur.startsWith(`${e.data.project}/`)) setCurrent(null)
        }
        if (["member.created", "member.updated", "member.deleted"].includes(e.type)) refreshMembers()
        if (eventWanted(e, me, state.current.tree, state.current.members)) {
          const chan = state.current.tree.flatMap((pr) => pr.channels).find((c) => c.id === e.channel_id)?.addr
          toastEvent(e, chan)
          if (e.type.startsWith("task.")) notifyBrowser("AgentHub · task", eventText(e).text)
          else notifyBrowser(e.type === "conv.needs_human" ? "AgentHub · odam kerak" : "AgentHub", eventText(e).text, chan)
        }
      } else if (p.t === "task") {
        const t = p.task as Task
        setOpenTasks((list) => {
          const rest = list.filter((x) => x.id !== t.id)
          return !p.deleted && ["todo", "doing", "review"].includes(t.status) ? [...rest, t] : rest
        })
        if (p.deleted)            // o'chgan taskning belgilari xabarlardan olib tashlanadi
          setMessages((prev) => {
            const out: typeof prev = {}
            for (const [k, list] of Object.entries(prev))
              out[k as unknown as number] = list.some((m) => m.task_id === t.id)
                ? list.map((m) => (m.task_id === t.id ? { ...m, task_id: null, task_part: null } : m))
                : list
            return out
          })
        window.dispatchEvent(new CustomEvent("ah:task", { detail: p }))
      } else if (p.t === "activity") {
        window.dispatchEvent(new CustomEvent("ah:activity", { detail: p }))
      } else if (p.t === "conv") {
        setConvs((c) => ({ ...c, [p.conv.id]: p.conv }))
      } else if (p.t === "presence") {
        setMembers((ms) => (ms[p.name] ? { ...ms, [p.name]: { ...ms[p.name], state: p.state } } : ms))
      }
    },
    [me, mergeMessages, addEvents, refreshTree, refreshMembers, setCurrent],
  )

  const resync = useCallback(async () => {
    await Promise.all([refreshTree(), refreshMembers()])
    api.notifyState().then((s) => setRules(s.rules)).catch(() => {})
    loadAlerts().catch(() => {})
    const open = await api.conversations("open")
    const recent = await api.conversations("all")
    setConvs(Object.fromEntries([...recent, ...open].map((c) => [c.id, c])))
    addEvents(await api.events({ limit: 150 }))
    api.tasks({ status: "open" }).then(setOpenTasks).catch(() => {})
    // uzilish paytida o'tkazib yuborilgan xabarlar: since=last_id
    const t = state.current.tree
    for (const [cid, list] of Object.entries(state.current.messages)) {
      const c = t.flatMap((p) => p.channels).find((x) => x.id === Number(cid))
      if (!c || !list.length) continue
      const fresh = await api.since(c.addr, list[list.length - 1].id, SINCE_LIMIT)
      if (fresh.length < SINCE_LIMIT) mergeMessages(c.id, fresh)
      else if (c.id === activeChannel.current) {
        state.current.messages = { ...state.current.messages, [c.id]: [] }   // loadChannel boshidan yuklasin
        setMessages((prev) => ({ ...prev, [c.id]: [] }))
        setEvents((prev) => prev.filter((e) => e.channel_id !== c.id))
        await loadChannel(c.addr, c.id)
      } else
        // uzoq uzilish: teshik qolmasin — kanal ochilganda qaytadan yuklanadi
        setMessages((prev) => {
          const { [c.id]: _gone, ...rest } = prev
          return rest
        })
    }
  }, [refreshTree, refreshMembers, addEvents, mergeMessages, loadChannel])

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

  const value = useMemo<HubState>(
    () => ({
      me,
      members,
      tree,
      connected,
      messages,
      events,
      convs,
      openTasks,
      current,
      setCurrent,
      loadChannel,
      loadOlder,
      refreshTree,
      refreshMembers,
      markRead,
      addEvents,
    }),
    [me, members, tree, connected, messages, events, convs, openTasks, current, setCurrent, loadChannel, loadOlder,
     refreshTree, refreshMembers, markRead, addEvents],
  )
  const names = useMemo(() => Object.keys(members).sort().join(" "), [members])
  return (
    <Ctx.Provider value={value}>
      <NamesCtx.Provider value={names}>{children}</NamesCtx.Provider>
    </Ctx.Provider>
  )
}
