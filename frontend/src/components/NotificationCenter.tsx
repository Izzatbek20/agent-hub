// Bildirishnomalar markazi: header'dagi qo'ng'iroqcha + ochiladigan panel (ilovalardagidek).
// Ma'lumot: lib/alerts.ts (server /api/alerts, WS {t:"alert"}). Qoidalar — "Bildirishnomalar" sozlamasidagi sayt qoidalari.
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import {
  deleteAlerts,
  loadAlerts,
  loadMoreAlerts,
  markAlerts,
  markAllAlerts,
  useAlerts,
} from "@/lib/alerts"
import type { AlertItem, RuleKey } from "@/lib/api"
import { eventText } from "@/lib/events"
import { ago, dayLabel, fullDate } from "@/lib/format"
import { PHRASE } from "@/lib/notify"
import { cn } from "@/lib/utils"
import {
  AtSign, Bell, BellOff, Bot, Check, CheckCheck, Circle, Eraser, Loader2, MessageSquare, MoreHorizontal, Reply,
  Settings, Trash2, X,
} from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { eventTitle, openChannel, openTasks, plain, TONE, TONE_TEXT } from "./Notify"
import { MemberAvatar, MemberName } from "./member"

type Tab = "all" | "personal" | "tasks" | "important"
const TABS: { key: Tab; label: string; rules: RuleKey[] | null }[] = [
  { key: "all", label: "Hammasi", rules: null },
  { key: "personal", label: "Menga", rules: ["mention", "reply", "agent_mention"] },
  { key: "tasks", label: "Tasklar", rules: ["tasks"] },
  { key: "important", label: "Muhim", rules: ["needs_human", "errors"] },
]
const PERSONAL: RuleKey[] = ["mention", "reply", "agent_mention"]

/** Alert bosilganda qayerga borish. */
function openAlert(a: AlertItem) {
  const e = a.data.event
  if (e?.type.startsWith("task.")) return openTasks(e.data.project ?? null, e.data.task)
  const chan = a.data.chan
  if (chan) openChannel(chan, a.message_id ?? undefined)
}

export function NotificationBell() {
  const { unread } = useAlerts()
  const [open, setOpen] = useState(false)
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip>
        <TooltipTrigger
          render={
            <PopoverTrigger
              render={
                <Button
                  variant={open ? "secondary" : "ghost"}
                  size="icon-sm"
                  className="relative"
                  aria-label={unread ? `Bildirishnomalar: ${unread} ta yangi` : "Bildirishnomalar"}
                />
              }
            />
          }
        >
          <Bell />
          {unread > 0 && (
            <span className="absolute -top-0.5 -right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] leading-none font-semibold text-white ring-2 ring-background">
              {unread > 99 ? "99+" : unread}
            </span>
          )}
        </TooltipTrigger>
        <TooltipContent>Bildirishnomalar</TooltipContent>
      </Tooltip>
      <PopoverContent className="flex max-h-[min(78vh,640px)] w-[400px] max-w-[calc(100vw-1rem)] flex-col overflow-hidden p-0">
        <Center onClose={() => setOpen(false)} />
      </PopoverContent>
    </Popover>
  )
}

function Center({ onClose }: { onClose: () => void }) {
  const { items, unread, more, loaded, loading } = useAlerts()
  const [tab, setTab] = useState<Tab>("all")
  const [onlyUnread, setOnlyUnread] = useState(false)

  useEffect(() => {
    if (!loaded) loadAlerts().catch((e) => toast.error(e.message))
  }, [loaded])

  const rulesOf = (t: Tab) => TABS.find((x) => x.key === t)!.rules
  const shown = useMemo(() => {
    const rules = rulesOf(tab)
    return items.filter((a) => (!rules || rules.includes(a.rule)) && (!onlyUnread || !a.read))
  }, [items, tab, onlyUnread])
  const unreadIn = (t: Tab) => {
    const rules = rulesOf(t)
    return items.filter((a) => !a.read && (!rules || rules.includes(a.rule))).length
  }
  // kunlar bo'yicha guruhlash (Bugun, Kecha, sana)
  const groups = useMemo(() => {
    const out: { day: string; list: AlertItem[] }[] = []
    for (const a of shown) {
      const d = dayLabel(a.created_at)
      if (out[out.length - 1]?.day !== d) out.push({ day: d, list: [] })
      out[out.length - 1].list.push(a)
    }
    return out
  }, [shown])

  const fail = (e: Error) => toast.error(e.message)

  return (
    <>
      <div className="flex items-center gap-1 border-b px-3 py-2">
        <div className="min-w-0 flex-1">
          <div className="font-semibold">Bildirishnomalar</div>
          <div className="text-xs text-muted-foreground">{unread ? `${unread} ta o'qilmagan` : "Hammasi o'qilgan"}</div>
        </div>
        <Tooltip>
          <TooltipTrigger
            render={<Button variant="ghost" size="icon-sm" disabled={!unread} onClick={() => markAllAlerts().catch(fail)} />}
          >
            <CheckCheck />
          </TooltipTrigger>
          <TooltipContent>Hammasini o'qilgan qilish</TooltipContent>
        </Tooltip>
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" aria-label="Yana" />}>
            <MoreHorizontal />
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-60">
            <DropdownMenuItem onClick={() => setOnlyUnread((v) => !v)}>
              <Circle /> {onlyUnread ? "Hammasini ko'rsatish" : "Faqat o'qilmaganlar"}
            </DropdownMenuItem>
            <DropdownMenuItem
              disabled={!items.some((a) => a.read)}
              onClick={() =>
                deleteAlerts({ read: true })
                  .then((n) => toast.success(`${n} ta o'qilgan bildirishnoma tozalandi`))
                  .catch(fail)
              }
            >
              <Eraser /> O'qilganlarni tozalash
            </DropdownMenuItem>
            <DropdownMenuItem
              variant="destructive"
              disabled={!items.length}
              onClick={() =>
                confirmAction({
                  title: "Barcha bildirishnomalar o'chirilsinmi?",
                  description: "Faqat sizning ro'yxatingizdan o'chadi — xabarlar va tasklar joyida qoladi.",
                  confirm: "O'chirish",
                  destructive: true,
                  action: async () => {
                    const n = await deleteAlerts({ all: true })
                    toast.success(`${n} ta bildirishnoma o'chirildi`)
                  },
                })
              }
            >
              <Trash2 /> Hammasini o'chirish
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              onClick={() => {
                onClose()
                window.dispatchEvent(new Event("ah:notify-settings"))
              }}
            >
              <Settings /> Bildirishnoma sozlamalari
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <div className="flex items-center gap-1 overflow-x-auto border-b px-2 py-1.5">
        {TABS.map((t) => {
          const n = unreadIn(t.key)
          return (
            <button
              key={t.key}
              onClick={() => setTab(t.key)}
              className={cn(
                "flex shrink-0 items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                tab === t.key ? "bg-secondary text-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {t.label}
              {n > 0 && (
                <span className={cn("rounded-full px-1.5 text-[10px] leading-4", tab === t.key ? "bg-primary text-primary-foreground" : "bg-muted-foreground/15")}>
                  {n}
                </span>
              )}
            </button>
          )
        })}
        {onlyUnread && (
          <button
            onClick={() => setOnlyUnread(false)}
            className="ml-auto flex shrink-0 items-center gap-1 rounded-md bg-primary/10 px-2 py-1 text-[11px] text-primary"
            title="Filtrni olib tashlash"
          >
            o'qilmagan <X className="size-3" />
          </button>
        )}
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {!loaded ? (
          <div className="flex items-center justify-center gap-2 p-8 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> Yuklanmoqda…
          </div>
        ) : !shown.length ? (
          <div className="flex flex-col items-center gap-2 px-6 py-10 text-center text-sm text-muted-foreground">
            <BellOff className="size-8 opacity-40" />
            <div className="font-medium text-foreground">{onlyUnread ? "O'qilmagan bildirishnoma yo'q" : "Bildirishnoma yo'q"}</div>
            <div className="max-w-64 text-xs">
              Sizni belgilashsa, javob berishsa, task berilsa yoki agentlarga odam kerak bo'lsa — shu yerda ko'rinadi.
            </div>
          </div>
        ) : (
          groups.map((g) => (
            <div key={g.day}>
              <div className="sticky top-0 z-10 bg-popover/95 px-3 pt-2 pb-1 text-[11px] font-medium tracking-wide text-muted-foreground uppercase backdrop-blur">
                {g.day}
              </div>
              {g.list.map((a) => (
                <Row
                  key={a.id}
                  a={a}
                  onOpen={() => {
                    if (!a.read) markAlerts([a.id]).catch(() => {})
                    openAlert(a)
                    onClose()
                  }}
                />
              ))}
            </div>
          ))
        )}
        {loaded && more && (
          <div className="p-2">
            <Button variant="ghost" size="sm" className="w-full" disabled={loading} onClick={() => loadMoreAlerts().catch(fail)}>
              {loading ? <Loader2 className="animate-spin" /> : null} Eskiroqlarini yuklash
            </Button>
          </div>
        )}
      </div>
    </>
  )
}

function Row({ a, onOpen }: { a: AlertItem; onOpen: () => void }) {
  const e = a.data.event
  const personal = PERSONAL.includes(a.rule)
  let icon, title, body, meta: string | null | undefined, quote: { author: string; body: string } | null | undefined
  if (a.kind === "event" && e) {
    const t = eventText(e)
    const Icon = t.Icon
    icon = (
      <div className={cn("flex size-8 items-center justify-center rounded-full bg-muted", TONE_TEXT[e.type.startsWith("task.") ? "blue" : t.tone])}>
        <Icon className="size-4" />
      </div>
    )
    title = (
      <>
        <b className="font-semibold">{eventTitle(e)}</b>
        {e.actor && <span className="text-muted-foreground"> · {e.actor}</span>}
      </>
    )
    body = t.text
    meta = e.type.startsWith("task.") ? `${e.data.project ?? ""} · task#${e.data.task}` : a.data.chan ? `#${a.data.chan}` : null
  } else {
    const au = a.data.author ?? { id: 0, name: "?", kind: "human" as const }
    const Badge = a.rule === "mention" || a.rule === "agent_mention" ? AtSign : a.rule === "reply" ? Reply : au.kind === "agent" ? Bot : MessageSquare
    icon = (
      <div className="relative">
        <MemberAvatar name={au.name} kind={au.kind} />
        <span
          className={cn(
            "absolute -right-1 -bottom-1 flex size-4 items-center justify-center rounded-full ring-2 ring-popover",
            personal ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground",
          )}
        >
          <Badge className="size-2.5" />
        </span>
      </div>
    )
    title = (
      <>
        <b className="font-semibold"><MemberName name={au.name} /></b> <span className="text-muted-foreground">{PHRASE[a.rule]}</span>
      </>
    )
    body = plain(a.data.body ?? "", 180)
    meta = a.data.chan ? `#${a.data.chan}` : null
    quote = a.data.parent
  }
  const accent = a.kind === "event" && e ? TONE[e.type.startsWith("task.") ? "blue" : eventText(e).tone] : personal ? TONE.blue : "bg-muted-foreground/40"

  return (
    <div
      role="button"
      tabIndex={0}
      onClick={onOpen}
      onKeyDown={(ev) => (ev.key === "Enter" || ev.key === " ") && (ev.preventDefault(), onOpen())}
      className={cn(
        "group relative flex cursor-pointer gap-3 px-3 py-2.5 outline-none hover:bg-muted/60 focus-visible:bg-muted/60",
        !a.read && "bg-primary/[0.04]",
      )}
    >
      {!a.read && <span className={cn("absolute inset-y-2 left-0 w-0.5 rounded-r", accent)} />}
      <div className="shrink-0 pt-0.5">{icon}</div>
      <div className="min-w-0 flex-1">
        <div className={cn("pr-14 text-sm leading-snug", a.read && "opacity-80")}>{title}</div>
        {quote && (
          <div className="mt-1 truncate border-l-2 pl-2 text-xs text-muted-foreground">
            ↩ {quote.author}: {plain(quote.body, 90)}
          </div>
        )}
        {body && <div className="mt-0.5 line-clamp-2 text-[13px] break-words text-muted-foreground">{body}</div>}
        <div className="mt-1 flex items-center gap-1.5 text-[11px] text-muted-foreground">
          {meta && <span className="truncate font-mono">{meta}</span>}
          {meta && <span>·</span>}
          <span className="shrink-0" title={fullDate(a.created_at)}>
            {ago(a.created_at)}
          </span>
        </div>
      </div>
      {!a.read && <span className="absolute top-3.5 right-3 size-2 rounded-full bg-primary group-hover:hidden group-focus-within:hidden" />}
      <div className="absolute top-2 right-2 hidden items-center gap-0.5 rounded-md bg-popover shadow-sm ring-1 ring-foreground/10 group-hover:flex group-focus-within:flex">
        <IconBtn
          label={a.read ? "O'qilmagan qilish" : "O'qilgan qilish"}
          onClick={() => markAlerts([a.id], !a.read).catch((err) => toast.error(err.message))}
        >
          {a.read ? <Circle /> : <Check />}
        </IconBtn>
        <IconBtn label="O'chirish" onClick={() => deleteAlerts({ ids: [a.id] }).catch((err) => toast.error(err.message))}>
          <X />
        </IconBtn>
      </div>
    </div>
  )
}

function IconBtn({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      title={label}
      aria-label={label}
      onClick={(ev) => {
        ev.stopPropagation()
        onClick()
      }}
      className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground [&_svg]:size-3.5"
    >
      {children}
    </button>
  )
}
