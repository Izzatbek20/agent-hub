import { stickerPlain } from "@/lib/stickers"
// Ilova ichidagi bildirishnomalar (o'ng yuqorida chiqadigan kartochkalar) va brauzer (OS) bildirishnomalari.
import { Button } from "@/components/ui/button"
import type { HubEvent, Message, RuleKey } from "@/lib/api"
import { PHRASE } from "@/lib/notify"
import { eventText, type Tone } from "@/lib/events"
import { cn } from "@/lib/utils"
import { AtSign, Bot, MessageSquare, Reply, X } from "lucide-react"
import type { ReactNode } from "react"
import { toast } from "sonner"
import { MemberAvatar } from "./member"

/** Kanalni (va xabarni) ochish: #/project/kanal?m=<id> */
export const openChannel = (chan: string, msgId?: number) => {
  location.hash = `#/${chan}` + (msgId ? `?m=${msgId}` : "")
}

/** Project tasklari sahifasi (va bitta taskni ochish): #/project/~tasks?t=<id> */
export const openTasks = (project: string | null, taskId?: number) => {
  location.hash = (project ? `#/${project}/~tasks` : "#/~tasks") + (taskId ? `?t=${taskId}` : "")
}

/** Markdown belgilarini olib, qisqa oddiy matn qiladi (ko'rinish uchun). */
export function plain(md: string, max = 220) {
  const t = stickerPlain(md)
    .replace(/```[\s\S]*?```/g, " [kod] ")
    .replace(/`([^`]*)`/g, "$1")
    .replace(/!\[[^\]]*\]\([^)]*\)/g, "[rasm]")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/^\s{0,3}(#{1,6}|>|[-*+]|\d+\.)\s+/gm, "")
    .replace(/(\*\*|__|~~|\*|_)(.+?)\1/g, "$2")
    .replace(/\s+/g, " ")
    .trim()
  return t.length > max ? t.slice(0, max - 1) + "…" : t
}

export const TONE: Record<Tone, string> = {
  green: "bg-emerald-500",
  gray: "bg-muted-foreground/50",
  orange: "bg-amber-500",
  red: "bg-destructive",
  blue: "bg-primary",
}
export const TONE_TEXT: Record<Tone, string> = {
  green: "text-emerald-500",
  gray: "text-muted-foreground",
  orange: "text-amber-500",
  red: "text-destructive",
  blue: "text-primary",
}

function Card({ id, accent, icon, title, meta, children, action }: {
  id: string | number
  accent: string
  icon: ReactNode
  title: ReactNode
  meta?: ReactNode
  children?: ReactNode
  action?: { label: string; onClick: () => void }
}) {
  return (
    <div className="relative flex w-[360px] max-w-[calc(100vw-2rem)] gap-3 overflow-hidden rounded-xl border bg-popover p-3 pl-4 text-popover-foreground shadow-lg">
      <span className={cn("absolute inset-y-0 left-0 w-1", accent)} />
      <div className="shrink-0">{icon}</div>
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex items-start gap-2 pr-5">
          <div className="min-w-0 flex-1 text-sm leading-snug">{title}</div>
        </div>
        {meta && <div className="truncate text-xs text-muted-foreground">{meta}</div>}
        {children && <div className="line-clamp-3 text-sm break-words text-muted-foreground">{children}</div>}
        {action && (
          <div className="pt-1">
            <Button
              size="xs"
              variant="secondary"
              onClick={() => {
                action.onClick()
                toast.dismiss(id)
              }}
            >
              {action.label}
            </Button>
          </div>
        )}
      </div>
      <button
        className="absolute top-2 right-2 rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
        onClick={() => toast.dismiss(id)}
        aria-label="Yopish"
      >
        <X className="size-3.5" />
      </button>
    </div>
  )
}

/** Muhim hodisa sarlavhasi (kartochka va bildirishnomalar markazi uchun bir xil). */
export function eventTitle(e: HubEvent) {
  if (e.type.startsWith("task.")) {
    const assigned = e.type === "task.created" || (e.data.fields ?? []).includes("assignee")
    return assigned ? "Sizga task berildi" : "Task holati o'zgardi"
  }
  return e.type === "conv.needs_human" ? "Odam kerak" : e.type === "agent.blocked" ? "Xabar bloklandi" : e.type === "agent.limit" ? "Agent limiti" : "Xato"
}

/** Sizni belgilashdi, javob berishdi yoki qoidangizga mos boshqa xabar. */
export function toastMessage(m: Message, reason: RuleKey) {
  const BadgeIcon = reason === "mention" || reason === "agent_mention" ? AtSign : reason === "reply" ? Reply : m.author.kind === "agent" ? Bot : MessageSquare
  const personal = reason === "mention" || reason === "reply" || reason === "agent_mention"
  const agent = m.author.kind === "agent"
  toast.custom(
    (id) => (
      <Card
        id={id}
        accent={agent ? "bg-agent" : "bg-primary"}
        icon={
          <div className="relative">
            <MemberAvatar name={m.author.name} kind={m.author.kind} />
            <span
              className={cn(
                "absolute -right-1 -bottom-1 flex size-4 items-center justify-center rounded-full ring-2 ring-popover",
                personal ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground",
              )}
            >
              <BadgeIcon className="size-2.5" />
            </span>
          </div>
        }
        title={
          <>
            <b className="font-semibold">{m.author.name}</b>{" "}
            <span className="text-muted-foreground">{PHRASE[reason]}</span>
          </>
        }
        meta={<span className="font-mono">#{m.chan}</span>}
        action={{ label: "Ochish", onClick: () => openChannel(m.chan, m.id) }}
      >
        {plain(m.body)}
      </Card>
    ),
    { id: `msg-${m.id}`, duration: personal ? 10_000 : 6_000 },
  )
}

/** Muhim hodisa: odam kerak, xato, limit, bloklash. */
export function toastEvent(e: HubEvent, chan?: string) {
  const { Icon, text, tone } = eventText(e)
  if (e.type.startsWith("task.")) {
    const d = e.data
    toast.custom(
      (id) => (
        <Card
          id={id}
          accent={TONE.blue}
          icon={
            <div className="flex size-8 items-center justify-center rounded-full bg-muted text-primary">
              <Icon className="size-4" />
            </div>
          }
          title={<b className="font-semibold">{eventTitle(e)}</b>}
          meta={<span className="font-mono">{d.project} · task#{d.task}</span>}
          action={{ label: "Ochish", onClick: () => openTasks(d.project, d.task) }}
        >
          {text}
        </Card>
      ),
      { id: `ev-${e.id}`, duration: 12_000 },
    )
    return
  }
  const title = eventTitle(e)
  toast.custom(
    (id) => (
      <Card
        id={id}
        accent={TONE[tone]}
        icon={
          <div className={cn("flex size-8 items-center justify-center rounded-full bg-muted", TONE_TEXT[tone])}>
            <Icon className="size-4" />
          </div>
        }
        title={<b className="font-semibold">{title}</b>}
        meta={chan ? <span className="font-mono">#{chan}</span> : undefined}
        action={chan ? { label: "Ko'rish", onClick: () => openChannel(chan) } : undefined}
      >
        {text}
      </Card>
    ),
    { id: `ev-${e.id}`, duration: e.type === "conv.needs_human" ? 20_000 : 10_000 },
  )
}

const ICON =
  "data:image/svg+xml," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="14" fill="#4f46e5"/><path d="M18 22h28a4 4 0 0 1 4 4v14a4 4 0 0 1-4 4H30l-8 7v-7h-4a4 4 0 0 1-4-4V26a4 4 0 0 1 4-4z" fill="#fff"/></svg>',
  )

/** Brauzer (operatsion tizim) bildirishnomasi — faqat sahifa yashirin bo'lganda (boshqa tab/oyna). Bosilsa — kanal ochiladi. */
export function notifyBrowser(title: string, body: string, chan?: string, msgId?: number) {
  try {
    if (!("Notification" in window) || Notification.permission !== "granted" || !document.hidden) return
    const n = new Notification(title, { body, icon: ICON, tag: chan ? `${chan}:${msgId ?? ""}` : title + body })
    n.onclick = () => {
      window.focus()
      if (chan) openChannel(chan, msgId)
      n.close()
    }
  } catch {
    /* qo'llab-quvvatlanmaydi */
  }
}
