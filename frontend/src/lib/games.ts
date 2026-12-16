// O'yinlar holati (X-O, Tosiq). Xabar matni `[ttt:ID]` / `[tosqin:ID]` — karta shu yerdan o'qiydi.
// Bir sahifadagi o'yinlar bitta so'rov bilan yuklanadi; o'zgarsa WS {t:"game"}.
import { useSyncExternalStore } from "react"
import { api, type Game, type WsPayload } from "./api"

/** [1] — tur (ttt | tosqin), [2] — id */
export const GAME_ONLY_RX = /^\s*\[(ttt|tosqin):(\d+)\]\s*$/

let games: Record<number, Game> = {}
const missing = new Set<number>()
const asked = new Set<number>()
const subs = new Set<() => void>()
let timer: number | undefined

const emit = () => subs.forEach((f) => f())

export function putGame(g: Game) {
  games = { ...games, [g.id]: g }
  emit()
}

function fetchSoon(id: number) {
  if (games[id] || asked.has(id)) return
  missing.add(id)
  window.clearTimeout(timer)
  timer = window.setTimeout(() => {
    const ids = [...missing]
    missing.clear()
    ids.forEach((i) => asked.add(i))
    api
      .games(ids)
      .then((list) => {
        games = { ...games, ...Object.fromEntries(list.map((g) => [g.id, g])) }
        emit()
      })
      .catch(() => ids.forEach((i) => asked.delete(i)))
  }, 30)
}

/** undefined — yuklanmoqda (yoki o'chirilgan). */
export function useGame(id: number): Game | undefined {
  return useSyncExternalStore(
    (f) => {
      subs.add(f)
      fetchSoon(id)
      return () => subs.delete(f)
    },
    () => games[id],
  )
}

export function gamesOnWs(p: WsPayload) {
  if (p.t === "game") putGame(p.game)
}
