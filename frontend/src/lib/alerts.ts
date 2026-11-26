// Bildirishnomalar markazi holati (header'dagi qo'ng'iroqcha). Server — /api/alerts, real-time — WS {t:"alert"}.
import { useSyncExternalStore } from "react"
import { api, type AlertItem, type WsPayload } from "./api"

export interface AlertsState {
  items: AlertItem[]
  unread: number
  more: boolean
  loaded: boolean
  loading: boolean
}

let state: AlertsState = { items: [], unread: 0, more: false, loaded: false, loading: false }
const subs = new Set<() => void>()
const set = (patch: Partial<AlertsState>) => {
  state = { ...state, ...patch }
  subs.forEach((f) => f())
}
const sortDesc = (xs: AlertItem[]) => xs.sort((a, b) => b.id - a.id)

export function useAlerts() {
  return useSyncExternalStore(
    (f) => {
      subs.add(f)
      return () => subs.delete(f)
    },
    () => state,
  )
}

/** Birinchi sahifa (ulanganda / qayta ulanganda). Avval yuklanganlar bilan birlashtiriladi. */
export async function loadAlerts() {
  const r = await api.alerts({ limit: 40 })
  const fresh = new Map(r.items.map((a) => [a.id, a]))
  const minFresh = r.items.length ? r.items[r.items.length - 1].id : Infinity
  // yangi sahifadan eskilarini saqlab qolamiz (ko'proq yuklangan bo'lsa)
  const older = state.items.filter((a) => a.id < minFresh && !fresh.has(a.id))
  set({ items: sortDesc([...r.items, ...older]), unread: r.unread, more: older.length ? state.more : r.more, loaded: true })
}

export async function loadMoreAlerts() {
  if (state.loading || !state.more) return
  const last = state.items[state.items.length - 1]
  set({ loading: true })
  try {
    const r = await api.alerts({ before: last?.id, limit: 40 })
    const have = new Set(state.items.map((a) => a.id))
    set({ items: sortDesc([...state.items, ...r.items.filter((a) => !have.has(a.id))]), more: r.more, unread: r.unread })
  } finally {
    set({ loading: false })
  }
}

function applyMark(ids: Set<number>, read: boolean) {
  set({ items: state.items.map((a) => (ids.has(a.id) ? { ...a, read } : a)) })
}

export async function markAlerts(ids: number[], read = true) {
  if (!ids.length) return
  applyMark(new Set(ids), read)        // darhol (optimistik), keyin server soni
  const r = await api.markAlerts({ ids, read })
  set({ unread: r.unread })
}

export async function markAllAlerts() {
  set({ items: state.items.map((a) => ({ ...a, read: true })), unread: 0 })
  const r = await api.markAlerts({ all: true })
  set({ unread: r.unread })
}

/** Kanal ochilganda/ko'rilganda — undagi bildirishnomalar o'qilgan. */
export async function markChannelAlerts(channelId: number) {
  if (!state.loaded) {     // hali yuklanmagan: faqat server (keyin loadAlerts to'g'ri holatni oladi)
    await api.markAlerts({ channel_id: channelId })
    return
  }
  const local = state.items.some((a) => a.channel_id === channelId && !a.read)
  if (!local && !state.more) return        // hamma yuklangan va o'qilmagani yo'q — so'rov shart emas
  set({ items: state.items.map((a) => (a.channel_id === channelId ? { ...a, read: true } : a)) })
  const r = await api.markAlerts({ channel_id: channelId })
  set({ unread: r.unread })
}

export async function deleteAlerts(body: { ids?: number[]; read?: boolean; all?: boolean }) {
  const r = await api.deleteAlerts(body)
  if (body.all) set({ items: [], more: false })
  else if (body.read) set({ items: state.items.filter((a) => !a.read) })
  else if (body.ids) {
    const gone = new Set(body.ids)
    set({ items: state.items.filter((a) => !gone.has(a.id)) })
  }
  set({ unread: r.unread })
  return r.deleted
}

/** hub.tsx WS oqimidan chaqiriladi. isViewing — shu kanal hozir ochiq va ko'rinib turibdimi (avto-o'qish). */
export function alertsOnWs(p: WsPayload, isViewing: (channelId: number | null) => boolean): void {
  if (p.t === "alert") {
    if (p.op === "new") {
      if (state.items.some((a) => a.id === p.alert.id)) return
      set({ items: sortDesc([p.alert, ...state.items]), unread: state.unread + 1 })
      // shu kanalni hozir ko'rib turibdi — darhol o'qilgan
      if (isViewing(p.alert.channel_id)) markAlerts([p.alert.id]).catch(() => {})
    } else if (p.op === "mark") {
      applyMark(new Set(p.ids), p.read)
      set({ unread: p.unread })
    } else if (p.op === "delete") {
      const gone = new Set(p.ids)
      set({ items: state.items.filter((a) => !gone.has(a.id)), unread: p.unread })
    }
  } else if (p.t === "message_delete") {
    const gone = new Set(p.ids)
    const lost = state.items.filter((a) => a.message_id && gone.has(a.message_id))
    if (lost.length) {
      set({
        items: state.items.filter((a) => !lost.includes(a)),
        unread: Math.max(0, state.unread - lost.filter((a) => !a.read).length),
      })
    }
  } else if (p.t === "channel_clear") {
    const before = state.items
    const left = before.filter((a) => !(a.kind === "message" && a.channel_id === p.channel_id))
    if (left.length !== before.length) {
      const lostUnread = before.filter((a) => !a.read && !left.includes(a)).length
      set({ items: left, unread: Math.max(0, state.unread - lostUnread) })
    }
  }
}
