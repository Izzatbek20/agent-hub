// Stikerlar kutubxonasi holati. Server — /api/stickers, o'zgarsa WS {t:"stickers"}.
// Xabarda `[:nom:]` — UI rasm ko'rsatadi, agent faqat `[stiker nom: ma'nosi]` matnini oladi.
import { useSyncExternalStore } from "react"
import { api, type Sticker, type WsPayload } from "./api"

export const STICKER_RX = /\[:([a-z0-9][a-z0-9_-]{0,31}):\]/g
export const NAME_RX = /^[a-z0-9][a-z0-9_-]{0,31}$/

interface State {
  list: Sticker[]
  byName: Record<string, Sticker>
  loaded: boolean
}
let state: State = { list: [], byName: {}, loaded: false }
let loading: Promise<void> | null = null
const subs = new Set<() => void>()

export function loadStickers(force = false): Promise<void> {
  if (loading && !force) return loading
  loading = api
    .stickers()
    .then((list) => {
      state = { list, byName: Object.fromEntries(list.map((s) => [s.name, s])), loaded: true }
      subs.forEach((f) => f())
    })
    .catch(() => {
      loading = null
    })
  return loading
}

/** Birinchi ishlatilganda yuklanadi (stikersiz sahifada so'rov yo'q). */
export function useStickers() {
  return useSyncExternalStore(
    (f) => {
      subs.add(f)
      if (!state.loaded) loadStickers()
      return () => subs.delete(f)
    },
    () => state,
  )
}

export function stickersOnWs(p: WsPayload) {
  if (p.t === "stickers" && (state.loaded || loading)) loadStickers(true)
}

/** Faqat stikerlardan iborat (bo'sh joydan tashqari) — katta ko'rsatiladi. */
export const onlyStickers = (text: string) => /\[:/.test(text) && !text.replace(STICKER_RX, "").trim()

/** Faqat 1-3 ta emoji — kattaroq shrift (Telegram kabi). */
const EMOJI_ONLY = /^(?:\p{Extended_Pictographic}|\p{Regional_Indicator}|[‍️⃣\u{1f3fb}-\u{1f3ff}]|\s)+$/u
export const onlyEmoji = (text: string) => {
  const t = text.trim()
  return !!t && t.length <= 16 && EMOJI_ONLY.test(t) && /\p{Extended_Pictographic}|\p{Regional_Indicator}/u.test(t)
}

/** Bir qatorli ko'rinish (javob iqtiboslari, toast): [:ok:] → 🖼 tasdiq */
export const stickerPlain = (text: string) =>
  text
    .replace(STICKER_RX, (_, n: string) => `🖼 ${state.byName[n]?.title ?? n}`)
    .replace(/\[ttt:\d+\]/g, "🎮 X-O")
    .replace(/\[tosqin:\d+\]/g, "🎮 Tosiq")
