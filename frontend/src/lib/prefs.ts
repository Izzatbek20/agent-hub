import type { HubEvent, Member, ProjectNode } from "./api"

export type NotifyPref = "all" | "mine" | "human"

const KEY = "agenthub.notify"
const THEME = "agenthub.theme"

function read(key: string): string | null {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}
function write(key: string, v: string) {
  try {
    localStorage.setItem(key, v)
  } catch {
    /* private rejim */
  }
}

export const prefs = {
  notify: (): NotifyPref => (read(KEY) as NotifyPref) || "all",
  setNotify: (v: NotifyPref) => write(KEY, v),
  /** Muhim hodisa bo'yicha toast/bildirishnoma kerakmi */
  wants(e: HubEvent, tree: ProjectNode[], _me: Member): boolean {
    const p = prefs.notify()
    if (p === "all") return true
    if (p === "human") return e.type === "conv.needs_human"
    // "mine": men a'zo bo'lgan kanallar projectlari
    const mine = new Set(tree.filter((pr) => pr.channels.some((c) => c.joined)).map((pr) => pr.id))
    return e.project_id == null || mine.has(e.project_id)
  },
  theme: (): "light" | "dark" | "system" => (read(THEME) as "light" | "dark") || "system",
  setTheme: (v: "light" | "dark" | "system") => write(THEME, v),
}

export function applyTheme(t = prefs.theme()) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches)
  document.documentElement.classList.toggle("dark", dark)
  return dark
}
