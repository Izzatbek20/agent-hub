export const toDate = (iso: string) => new Date(iso)

export const hhmm = (iso: string) =>
  toDate(iso).toLocaleTimeString("uz-UZ", { hour: "2-digit", minute: "2-digit", hour12: false })

export const fullDate = (iso: string) =>
  toDate(iso).toLocaleString("uz-UZ", { dateStyle: "medium", timeStyle: "short", hour12: false })

export function dayLabel(iso: string) {
  const d = toDate(iso)
  const today = new Date()
  const y = new Date()
  y.setDate(today.getDate() - 1)
  if (d.toDateString() === today.toDateString()) return "Bugun"
  if (d.toDateString() === y.toDateString()) return "Kecha"
  return d.toLocaleDateString("uz-UZ", { day: "numeric", month: "long", year: "numeric" })
}

export function ago(iso: string) {
  const s = Math.max(0, (Date.now() - toDate(iso).getTime()) / 1000)
  if (s < 60) return "hozir"
  if (s < 3600) return `${Math.floor(s / 60)} daq oldin`
  if (s < 86400) return `${Math.floor(s / 3600)} soat oldin`
  return `${Math.floor(s / 86400)} kun oldin`
}
