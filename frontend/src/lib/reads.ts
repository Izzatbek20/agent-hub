// "Kim ko'rdi": kanal a'zolarining o'qish kursorlari (kanal ochilganda yuklanadi, WS {t:"read"} bilan yangilanadi).
// Xabarni ko'rgan = last_id >= xabar id, yoki agent uni bildirishnoma orqali (inbox/get) ko'rgan (extra).
import { useMemo, useSyncExternalStore } from "react"
import { api, type Reader, type WsPayload } from "./api"

type ChanReads = { members: Map<string, Reader>; extra: Map<string, Set<number>> }

const store = new Map<number, ChanReads>()
const listeners = new Set<() => void>()
let version = 0
const emit = () => {
  version++
  listeners.forEach((l) => l())
}

export function loadReads(addr: string, channelId: number) {
  api
    .reads(addr)
    .then((r) => {
      store.set(channelId, {
        members: new Map(r.members.map((m) => [m.name, m])),
        extra: new Map(Object.entries(r.extra).map(([k, v]) => [k, new Set(v)])),
      })
      emit()
    })
    .catch(() => {})
}

export function readsOnWs(p: WsPayload) {
  if (p.t !== "read") return
  const s = store.get(p.channel_id)
  if (!s) return
  const cur = s.members.get(p.member)
  if (cur && cur.last_id >= p.last_id) return
  s.members.set(p.member, { name: p.member, kind: p.kind, last_id: p.last_id, at: p.at })
  emit()
}

export type MsgReaders = { seen: Reader[]; unseen: Reader[] }

/** Xabarni kim ko'rdi / ko'rmadi (muallifdan tashqari). Ma'lumot hali yuklanmagan bo'lsa — null. */
export function useReaders(channelId: number, msgId: number, author: string): MsgReaders | null {
  const v = useSyncExternalStore(
    (l) => {
      listeners.add(l)
      return () => listeners.delete(l)
    },
    () => version,
  )
  return useMemo(() => {
    const s = store.get(channelId)
    if (!s) return null
    const seen: Reader[] = []
    const unseen: Reader[] = []
    for (const r of s.members.values()) {
      if (r.name === author) continue
      if (r.last_id >= msgId) seen.push(r)
      else if (s.extra.get(r.name)?.has(msgId)) seen.push({ ...r, at: null })
      else unseen.push(r)
    }
    seen.sort((a, b) => (a.at ?? "").localeCompare(b.at ?? "") || a.name.localeCompare(b.name))
    unseen.sort((a, b) => a.name.localeCompare(b.name))
    return { seen, unseen }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [v, channelId, msgId, author])
}
