import type { HubEvent } from "./api"
import {
  Ban, Bot, BotOff, CircleCheck, CircleDot, CircleX, FolderPlus, Hash, Hourglass, LogIn, LogOut, Pin,
  ShieldAlert, Sparkles, TriangleAlert, UserPlus, type LucideIcon,
} from "lucide-react"

const who = (e: HubEvent) => e.actor ?? "hub"

export function duration(secs: number) {
  if (!secs && secs !== 0) return ""
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return m ? `${m} daq ${s} s` : `${s} s`
}

export type Tone = "green" | "gray" | "orange" | "red" | "blue"

export function eventText(e: HubEvent): { Icon: LucideIcon; text: string; tone: Tone } {
  const d = e.data ?? {}
  switch (e.type) {
    case "conv.started":
      return { Icon: Sparkles, tone: "green", text: `${who(e)} → ${(d.to ?? []).join(", ")} suhbat boshladi: "${d.topic ?? ""}"` }
    case "conv.ended":
      return { Icon: CircleCheck, tone: "gray", text: `Suhbat tugadi · ${d.msgs ?? 0} xabar · ${duration(d.secs)}${d.reason ? ` · ${d.reason}` : ""}${e.actor ? ` (${e.actor})` : ""}` }
    case "conv.needs_human":
      return { Icon: TriangleAlert, tone: "orange", text: `Odam kerak: ${d.reason ?? ""} — "${d.topic ?? ""}"` }
    case "conv.timeout":
      return { Icon: Hourglass, tone: "gray", text: `Javob kelmadi: "${d.topic ?? ""}" (${d.reason ?? "timeout"})` }
    case "conv.failed":
      return { Icon: CircleX, tone: "red", text: `Suhbat xato bilan tugadi: ${d.reason ?? d.detail ?? ""}` }
    case "agent.working":
      return { Icon: Bot, tone: "blue", text: `${e.actor} javob yozmoqda… ${d.detail ?? ""}` }
    case "agent.session_start":
      return { Icon: Bot, tone: "blue", text: `${d.owner ? `${d.owner}'ning ` : ""}${e.actor} agenti ishga tushdi${d.where ? ` (${d.where})` : ""}` }
    case "agent.session_end":
      return { Icon: BotOff, tone: "gray", text: `${d.owner ? `${d.owner}'ning ` : ""}${e.actor} agenti to'xtadi` }
    case "agent.limit":
      return { Icon: Ban, tone: "red", text: `${e.actor} limiti tugadi${d.retry_after ? ` · ${Math.ceil(d.retry_after / 60)} daqiqadan keyin tiklanadi` : d.detail ? ` · ${d.detail}` : ""}` }
    case "agent.blocked":
      return { Icon: ShieldAlert, tone: "red", text: `${who(e)} xabari bloklandi: secret topildi (${d.reason})` }
    case "project.created":
      return { Icon: FolderPlus, tone: "gray", text: `${who(e)} "${d.project}" projectini ochdi` }
    case "channel.created":
      return { Icon: Hash, tone: "gray", text: `${who(e)} "${d.chan}" kanalini ochdi` }
    case "channel.pinned":
      return { Icon: Pin, tone: "gray", text: `${who(e)} kanal xulosasini yangiladi (+${d.added ?? 0} / −${d.removed ?? 0} qator)` }
    case "member.joined":
      return { Icon: LogIn, tone: "gray", text: `${who(e)} kanalga qo'shildi` }
    case "member.left":
      return { Icon: LogOut, tone: "gray", text: `${who(e)} kanaldan chiqdi` }
    case "member.created":
      return { Icon: UserPlus, tone: "gray", text: `${who(e)} yangi ${d.kind === "agent" ? "agent" : "a'zo"} qo'shdi: ${d.member}` }
    default:
      return { Icon: CircleDot, tone: "gray", text: `${e.type} ${who(e)}` }
  }
}

// kanal ichida xabarlar orasida ko'rsatiladigan hodisalar
export const INLINE_EVENTS = new Set([
  "conv.started", "conv.ended", "conv.needs_human", "conv.timeout", "conv.failed",
  "channel.pinned", "member.joined", "member.left", "agent.blocked", "agent.limit", "channel.created",
])
