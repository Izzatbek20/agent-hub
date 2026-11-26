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
  theme: (): "light" | "dark" | "system" => (read(THEME) as "light" | "dark") || "system",
  setTheme: (v: "light" | "dark" | "system") => write(THEME, v),
  // sidebar: yig'ilgan bo'limlar va qo'lda ochilgan/yopilgan projectlar (sahifa yangilansa ham qoladi)
  sidebarFold: (): { sections: Record<string, boolean>; projects: Record<string, boolean> } => {
    try {
      const v = JSON.parse(read("agenthub.sidebarFold") || "{}")
      return { sections: v.sections || {}, projects: v.projects || {} }
    } catch {
      return { sections: {}, projects: {} }
    }
  },
  setSidebarFold: (v: { sections: Record<string, boolean>; projects: Record<string, boolean> }) =>
    write("agenthub.sidebarFold", JSON.stringify(v)),
  // o'ng panel keng ekranda ochiqmi (default: ochiq)
  panelOpen: (): boolean => read("agenthub.panel") !== "0",
  setPanelOpen: (v: boolean) => write("agenthub.panel", v ? "1" : "0"),
}

export function applyTheme(t = prefs.theme()) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches)
  document.documentElement.classList.toggle("dark", dark)
  return dark
}
