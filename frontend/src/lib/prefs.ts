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
}

export function applyTheme(t = prefs.theme()) {
  const dark = t === "dark" || (t === "system" && matchMedia("(prefers-color-scheme: dark)").matches)
  document.documentElement.classList.toggle("dark", dark)
  return dark
}
