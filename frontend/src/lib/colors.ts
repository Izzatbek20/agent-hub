// Profil ranglari — backend routers/events.py COLORS bilan bir xil ro'yxat.
// Kulrang/qora/oq/sariq yo'q: matn bilan adashmasin. Har a'zoda boshqacha (server takrorlashga yo'l qo'ymaydi).
// bg — avatar foni (500), light/dark — ism matni: yorug' fonda to'q (700), qorong'ida och (300) — doim o'qiladi.
export const COLORS: Record<string, { label: string; bg: string; light: string; dark: string }> = {
  red: { label: "Qizil", bg: "#ef4444", light: "#b91c1c", dark: "#fca5a5" },
  orange: { label: "To'q sariq", bg: "#f97316", light: "#c2410c", dark: "#fdba74" },
  amber: { label: "Qahrabo", bg: "#f59e0b", light: "#b45309", dark: "#fcd34d" },
  lime: { label: "Laym", bg: "#84cc16", light: "#4d7c0f", dark: "#bef264" },
  green: { label: "Yashil", bg: "#22c55e", light: "#15803d", dark: "#86efac" },
  emerald: { label: "Zumrad", bg: "#10b981", light: "#047857", dark: "#6ee7b7" },
  teal: { label: "Firuza", bg: "#14b8a6", light: "#0f766e", dark: "#5eead4" },
  cyan: { label: "Moviy", bg: "#06b6d4", light: "#0e7490", dark: "#67e8f9" },
  sky: { label: "Osmon", bg: "#0ea5e9", light: "#0369a1", dark: "#7dd3fc" },
  blue: { label: "Ko'k", bg: "#3b82f6", light: "#1d4ed8", dark: "#93c5fd" },
  indigo: { label: "Indigo", bg: "#6366f1", light: "#4338ca", dark: "#a5b4fc" },
  violet: { label: "Binafsha", bg: "#8b5cf6", light: "#6d28d9", dark: "#c4b5fd" },
  purple: { label: "Siyohrang", bg: "#a855f7", light: "#7e22ce", dark: "#d8b4fe" },
  fuchsia: { label: "Fuksiya", bg: "#d946ef", light: "#a21caf", dark: "#f0abfc" },
  pink: { label: "Pushti", bg: "#ec4899", light: "#be185d", dark: "#f9a8d4" },
  rose: { label: "Atirgul", bg: "#f43f5e", light: "#be123c", dark: "#fda4af" },
}

/** Ism matni uchun: className "member-color" + shu style (index.css yorug'/qorong'i tusini tanlaydi). */
export const nameStyle = (color: string | null | undefined) => {
  const c = color ? COLORS[color] : undefined
  return c ? ({ "--mc-l": c.light, "--mc-d": c.dark } as React.CSSProperties) : undefined
}

/** Avatar manbasi: "/st/…" rasm yoki emoji. */
export function avatarOf(avatar: string | null | undefined): { img?: string; emoji?: string } {
  if (!avatar) return {}
  if (avatar.startsWith("st:")) return { img: "/st/" + avatar.slice(3) }
  if (avatar.startsWith("emoji:")) return { emoji: avatar.slice(6) }
  return {}
}

/** A'zoning ko'rinadigan rangi: o'zi tanlagani; agent tanlamagan bo'lsa — egasining rangi (agent egasiniki ekani ko'rinsin). */
export function colorOf(
  members: Record<string, { color?: string | null; kind: string; owner: string | null }>,
  name: string | null | undefined,
): string | null {
  const m = name ? members[name] : undefined
  if (!m) return null
  if (m.color) return m.color
  return m.kind === "agent" && m.owner ? (members[m.owner]?.color ?? null) : null
}
