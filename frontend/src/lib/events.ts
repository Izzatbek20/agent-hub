import type { HubEvent } from "./api"
import {
  Ban, CircleCheck, CircleDot, CircleX, FolderPlus, Hash, Hourglass, LogIn, LogOut, Pin,
  ShieldAlert, Sparkles, ListTodo, ListChecks, Trash2, Archive, ArchiveRestore, Eraser, Pencil, TriangleAlert, UserMinus, UserPen, UserPlus, type LucideIcon,
} from "lucide-react"

const who = (e: HubEvent) => e.actor ?? "hub"

export function duration(secs: number) {
  if (!secs && secs !== 0) return ""
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return m ? `${m} daq ${s} s` : `${s} s`
}

export const STATUS_UZ: Record<string, string> = {
  todo: "Qilinadi",
  doing: "Jarayonda",
  review: "Tekshiruvda",
  done: "Bajarildi",
  cancelled: "Bekor qilindi",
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
    case "member.removed":
      return { Icon: UserMinus, tone: "gray", text: `${who(e)} ${d.member} ni kanaldan chiqardi` }
    case "message.deleted":
      return { Icon: Trash2, tone: "gray", text: `${who(e)} ${d.count} ta xabarni o'chirdi` + (d.authors?.length ? ` (${d.authors.join(", ")})` : "") }
    case "channel.cleared":
      return { Icon: Eraser, tone: "orange", text: `${who(e)} "${d.chan}" kanalini tozaladi (${d.count} xabar)` }
    case "channel.updated":
      return { Icon: Pencil, tone: "gray", text: d.old !== d.chan ? `${who(e)} kanalni qayta nomladi: ${d.old} → ${d.chan}` : `${who(e)} "${d.chan}" mavzusini o'zgartirdi` }
    case "channel.archived":
      return { Icon: Archive, tone: "gray", text: `${who(e)} "${d.chan}" kanalini arxivladi` }
    case "channel.unarchived":
      return { Icon: ArchiveRestore, tone: "gray", text: `${who(e)} "${d.chan}" kanalini arxivdan chiqardi` }
    case "channel.deleted":
      return { Icon: Trash2, tone: "orange", text: `${who(e)} "${d.chan}" kanalini o'chirdi` }
    case "project.updated":
      return { Icon: Pencil, tone: "gray", text: d.old !== d.project ? `${who(e)} projectni qayta nomladi: ${d.old} → ${d.project}` : `${who(e)} "${d.project}" projectini tahrirladi` }
    case "project.deleted":
      return { Icon: Trash2, tone: "orange", text: `${who(e)} "${d.name}" projectini o'chirdi` }
    case "member.updated":
      return { Icon: UserPen, tone: "gray", text: `${who(e)} ${d.member} profilini yangiladi` }
    case "member.deleted":
      return { Icon: UserMinus, tone: "gray", text: `${who(e)} ${d.kind === "agent" ? "agentni" : "a'zoni"} o'chirdi: ${d.member}` }
    case "task.created":
      return { Icon: ListTodo, tone: "blue", text: `${who(e)} task yozdi: "${d.title}"${d.to ? ` → ${d.to} qiladi` : ""}` }
    case "task.updated": {
      const f: string[] = d.fields ?? []
      const what = f.includes("status")
        ? `holatini o'zgartirdi: ${STATUS_UZ[d.old_status] ?? d.old_status} → ${STATUS_UZ[d.status] ?? d.status}`
        : f.includes("assignee")
          ? d.to ? `${d.to} ga biriktirdi` : "bajaruvchisini olib tashladi"
          : f.includes("back_done") || f.includes("front_done")
            ? `${f.includes("back_done") ? "backend" : "frontend"} qismini belgiladi`
            : f.some((x) => x === "back" || x === "front" || x.endsWith("_to"))
              ? "backend/frontend qismlarini tahrirladi"
              : "tahrirladi"
      return { Icon: d.status === "done" ? CircleCheck : ListChecks, tone: d.status === "done" ? "green" : "gray", text: `${who(e)} task#${d.task} "${d.title}" ${what}` }
    }
    case "task.deleted":
      return { Icon: Trash2, tone: "gray", text: `${who(e)} task#${d.task} "${d.title}" ni o'chirdi` }
    default:
      return { Icon: CircleDot, tone: "gray", text: `${e.type} ${who(e)}` }
  }
}

// kanal ichida xabarlar orasida ko'rsatiladigan hodisalar
export const INLINE_EVENTS = new Set([
  "conv.started", "conv.ended", "conv.needs_human", "conv.timeout", "conv.failed",
  "channel.pinned", "member.joined", "member.left", "agent.blocked", "agent.limit", "channel.created",
  "member.removed", "message.deleted", "channel.cleared", "channel.updated", "channel.archived", "channel.unarchived",
  "task.created", "task.updated", "task.deleted",
])
