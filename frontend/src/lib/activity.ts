// Agent faolligi: xabar belgilari uchun kesh (bir nechta xabar bitta so'rovda) va formatlash
import { useSyncExternalStore } from "react"
import { api, type MsgUsage } from "./api"

const cache = new Map<number, MsgUsage | null>()
const want = new Set<number>()
const listeners = new Set<() => void>()
let timer: ReturnType<typeof setTimeout> | null = null

const emit = () => listeners.forEach((l) => l())

function flush() {
  timer = null
  const ids = [...want].slice(0, 200)
  ids.forEach((id) => want.delete(id))
  if (!ids.length) return
  api
    .activityMessages(ids)
    .then((r) => {
      for (const id of ids) cache.set(id, r[String(id)] ?? null)
      emit()
    })
    .catch(() => ids.forEach((id) => cache.set(id, null)))
    .finally(() => {
      if (want.size) timer = setTimeout(flush, 50)
    })
}

function request(id: number) {
  if (cache.has(id) || want.has(id)) return
  want.add(id)
  timer ??= setTimeout(flush, 80)
}

// hook turn'ni yuborganda (agent javobidan bir oz keyin) — shu xabarlar qayta so'raladi
if (typeof window !== "undefined")
  window.addEventListener("ah:activity", (e) => {
    const ids: number[] = (e as CustomEvent).detail?.msg_ids ?? []
    ids.forEach((id) => {
      cache.delete(id)
      request(id)
    })
    emit()
  })

export function useMsgUsage(id: number, enabled = true): MsgUsage | null | undefined {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => {
      if (!enabled) return null
      if (!cache.has(id)) request(id)
      return cache.get(id)
    },
  )
}

export function fmtTok(n: number | null | undefined) {
  if (n == null) return "—"
  if (n < 1000) return String(n)
  if (n < 1_000_000) return `${(n / 1000).toFixed(n < 10_000 ? 1 : 0)}k`
  return `${(n / 1_000_000).toFixed(n < 10_000_000 ? 2 : 1)}M`
}

export function fmtUsd(n: number | null | undefined) {
  if (n == null) return "—"
  if (n === 0) return "$0"
  if (n < 0.01) return "<$0.01"
  return `$${n < 100 ? n.toFixed(2) : Math.round(n)}`
}

export function fmtMs(ms: number | null | undefined) {
  if (ms == null) return "—"
  if (ms < 1000) return `${ms} ms`
  const s = ms / 1000
  if (s < 60) return `${s < 10 ? s.toFixed(1) : Math.round(s)} s`
  if (s < 3600) return `${Math.floor(s / 60)} daq ${Math.round(s % 60)} s`
  return `${(s / 3600).toFixed(1)} soat`
}

export const fmtSec = (s: number | null | undefined) => (s == null ? "—" : fmtMs(s * 1000))

export const openActivity = (q: { agent?: string; turn?: number; session?: string } = {}) => {
  const p = new URLSearchParams(Object.entries(q).filter(([, v]) => v != null && v !== "").map(([k, v]) => [k, String(v)]))
  location.hash = `#/~activity${p.size ? `?${p}` : ""}`
}

export const TRANSPORT: Record<string, string> = {
  http: "HTTP",
  "stdio-py": "stdio · Python",
  "stdio-node": "stdio · Node",
  stdio: "stdio",
  hook: "hook",
}
