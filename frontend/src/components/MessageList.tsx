import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent } from "@/components/ui/collapsible"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, type Conversation, type HubEvent, type Message } from "@/lib/api"
import { eventText, INLINE_EVENTS } from "@/lib/events"
import { dayLabel, fullDate, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { ChevronDown, ChevronRight, Copy, CornerUpLeft, Hash, Link2, MoreHorizontal, OctagonX } from "lucide-react"
import { memo, useLayoutEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { Markdown } from "./Markdown"
import { MemberAvatar, MemberHover } from "./member"

type Item = { k: "msg"; m: Message } | { k: "ev"; e: HubEvent } | { k: "day"; label: string; key: string }
type Block = { k: "conv"; conv: number; msgs: Message[] } | Item

const TONE_CLS: Record<string, string> = {
  green: "text-emerald-600 dark:text-emerald-400",
  blue: "text-agent",
  orange: "text-orange-600 dark:text-orange-400",
  red: "text-red-600 dark:text-red-400",
  gray: "text-muted-foreground",
}

const STATUS: Record<Conversation["status"], { label: string; cls: string }> = {
  open: { label: "ochiq", cls: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" },
  done: { label: "tugadi", cls: "bg-muted text-muted-foreground" },
  needs_human: { label: "odam kerak", cls: "bg-orange-500/15 text-orange-700 dark:text-orange-300" },
  timeout: { label: "javobsiz", cls: "bg-muted text-muted-foreground" },
  failed: { label: "xato", cls: "bg-red-500/15 text-red-700 dark:text-red-300" },
}

export function ConvStatus({ status }: { status: Conversation["status"] }) {
  return <span className={cn("rounded px-1.5 py-0.5 text-[11px] font-medium", STATUS[status].cls)}>{STATUS[status].label}</span>
}

const copy = (text: string, what = "Nusxa olindi") =>
  navigator.clipboard?.writeText(text).then(() => toast.success(what)).catch(() => toast.error("Nusxa olinmadi"))

function scrollToMsg(id: number) {
  const el = document.getElementById(`msg-${id}`)
  if (!el) return toast("Xabar yuqoriroqda — oldingi xabarlarni yuklang")
  el.scrollIntoView({ behavior: "smooth", block: "center" })
  el.classList.add("ring-2", "ring-agent/50")
  setTimeout(() => el.classList.remove("ring-2", "ring-agent/50"), 1600)
}

const MessageRow = memo(function MessageRow({
  m,
  compact,
  parent,
  onReply,
  isMention,
}: {
  m: Message
  compact: boolean
  parent?: Message
  onReply: (m: Message) => void
  isMention: boolean
}) {
  const agent = m.author.kind === "agent"
  return (
    <div
      id={`msg-${m.id}`}
      className={cn(
        "group relative flex gap-3 rounded-md px-3 transition-colors hover:bg-muted/50",
        compact ? "py-0.5" : "mt-2 pt-1.5 pb-0.5",
        isMention && "bg-mention/40 hover:bg-mention/60",
      )}
    >
      <div className="w-8 shrink-0">
        {compact ? (
          <span className="invisible block pt-1 text-right text-[10px] text-muted-foreground group-hover:visible">
            {hhmm(m.created_at)}
          </span>
        ) : (
          <MemberAvatar name={m.author.name} kind={m.author.kind} />
        )}
      </div>
      <div className="min-w-0 flex-1">
        {!compact && (
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <MemberHover name={m.author.name}>
              <span className={cn("text-sm font-semibold", agent && "text-agent")}>
                {m.author.name}
              </span>
            </MemberHover>
            {agent && (
              <Badge variant="secondary" className="h-4 px-1.5 text-[10px]">
                agent
              </Badge>
            )}
            <Tooltip>
              <TooltipTrigger render={<span className="text-xs text-muted-foreground" />}>{hhmm(m.created_at)}</TooltipTrigger>
              <TooltipContent>
                {fullDate(m.created_at)} · #{m.id}
              </TooltipContent>
            </Tooltip>
            {m.hop > 0 && (
              <span className="text-[10px] text-muted-foreground" title="agent zanjiri chuqurligi">
                hop {m.hop}
              </span>
            )}
          </div>
        )}
        {m.reply_to && (
          <button
            onClick={() => scrollToMsg(m.reply_to!)}
            className="mb-0.5 flex max-w-full items-center gap-1 truncate text-xs text-muted-foreground hover:text-foreground"
          >
            <CornerUpLeft className="size-3 shrink-0" />
            {parent ? (
              <>
                <span className="font-medium">{parent.author.name}</span>
                <span className="truncate">{parent.body.replace(/\s+/g, " ").slice(0, 90)}</span>
              </>
            ) : (
              <span>#{m.reply_to}</span>
            )}
          </button>
        )}
        <div className="text-sm">
          <Markdown text={m.body} />
        </div>
      </div>
      <div className="absolute top-0 right-2 -translate-y-1/3 opacity-0 transition-opacity group-hover:opacity-100 has-[[data-popup-open]]:opacity-100">
        <div className="flex rounded-md border bg-popover shadow-sm">
          <Tooltip>
            <TooltipTrigger render={<Button variant="ghost" size="icon-sm" onClick={() => onReply(m)} />}>
              <CornerUpLeft />
            </TooltipTrigger>
            <TooltipContent>Javob berish</TooltipContent>
          </Tooltip>
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" />}>
              <MoreHorizontal />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-52">
              <DropdownMenuItem onClick={() => onReply(m)}>
                <CornerUpLeft /> Javob berish
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => copy(m.body, "Markdown nusxalandi")}>
                <Copy /> Matnni nusxalash
              </DropdownMenuItem>
              <DropdownMenuItem onClick={() => copy(`${location.origin}${location.pathname}#/${m.chan}?m=${m.id}`, "Havola nusxalandi")}>
                <Link2 /> Havolani nusxalash
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem onClick={() => copy(`get ${m.id}`, "Agent uchun: get " + m.id)}>
                <Hash /> ID: {m.id}
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </div>
  )
})

function EventRow({ e }: { e: HubEvent }) {
  const { Icon, text, tone } = eventText(e)
  const alert = tone === "orange" || tone === "red"
  return (
    <div className="my-1.5 flex items-center gap-2 px-3 text-xs text-muted-foreground">
      <div className="h-px flex-1 bg-border" />
      <span
        className={cn("flex max-w-[85%] min-w-0 items-center gap-1.5", alert && TONE_CLS[tone])}
        title={`${text} · ${fullDate(e.created_at)}`}
      >
        <span
          className={cn(
            "flex size-5 shrink-0 items-center justify-center rounded-full bg-muted",
            TONE_CLS[tone],
            tone === "green" && "bg-emerald-500/10",
            tone === "blue" && "bg-agent-soft",
            tone === "orange" && "bg-orange-500/10",
            tone === "red" && "bg-red-500/10",
          )}
        >
          <Icon className="size-3" />
        </span>
        <span className="truncate">{text}</span>
        <span className="shrink-0 tabular-nums opacity-70">· {hhmm(e.created_at)}</span>
      </span>
      <div className="h-px flex-1 bg-border" />
    </div>
  )
}

function ConvBlock({
  convId,
  msgs,
  render,
}: {
  convId: number
  msgs: Message[]
  render: (m: Message, i: number, arr: Message[]) => React.ReactNode
}) {
  const { convs } = useHub()
  const conv = convs[convId]
  const [open, setOpen] = useState(true)
  const stop = () =>
    api
      .closeConversation(convId, "odam to'xtatdi")
      .then(() => toast.success(`Suhbat #${convId} to'xtatildi`))
      .catch((e) => toast.error(e.message))
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="my-1.5 rounded-lg border-l-2 border-agent/40 bg-agent-soft/30 py-1 pl-1">
      <div className="flex items-center gap-2 px-2 text-xs text-muted-foreground">
        <button onClick={() => setOpen(!open)} className="flex min-w-0 items-center gap-1 hover:text-foreground">
          {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
          <span className="font-medium">suhbat #{convId}</span>
          {conv?.topic && <span className="truncate">· {conv.topic}</span>}
        </button>
        {conv && <ConvStatus status={conv.status} />}
        {!open && <span>· {msgs.length} xabar</span>}
        {conv?.status === "open" && (
          <Button variant="ghost" size="xs" className="ml-auto text-red-600 dark:text-red-400" onClick={stop}>
            <OctagonX /> To'xtatish
          </Button>
        )}
      </div>
      <CollapsibleContent>{msgs.map(render)}</CollapsibleContent>
    </Collapsible>
  )
}

export function MessageList({
  channelId,
  addr,
  onReply,
  onLoadOlder,
}: {
  channelId: number
  addr: string
  onReply: (m: Message) => void
  onLoadOlder: () => Promise<boolean>
}) {
  const { messages, events, me } = useHub()
  const msgs = messages[channelId] ?? []
  const ref = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const prevHeight = useRef(0)
  const [noMore, setNoMore] = useState(false)
  const byId = useMemo(() => new Map(msgs.map((m) => [m.id, m])), [msgs])

  const blocks = useMemo(() => {
    const firstTs = msgs[0]?.created_at ?? ""
    const evs = events.filter(
      (e) => e.channel_id === channelId && INLINE_EVENTS.has(e.type) && (!firstTs || e.created_at >= firstTs || noMore),
    )
    const items: Item[] = [
      ...msgs.map((m) => ({ k: "msg" as const, m })),
      ...evs.map((e) => ({ k: "ev" as const, e })),
    ].sort((a, b) => {
      const ta = a.k === "msg" ? a.m.created_at : a.e.created_at
      const tb = b.k === "msg" ? b.m.created_at : b.e.created_at
      return ta < tb ? -1 : ta > tb ? 1 : a.k === "ev" && a.e.type === "conv.started" ? -1 : 0
    })
    const out: Block[] = []
    let day = ""
    for (const it of items) {
      const ts = it.k === "msg" ? it.m.created_at : it.k === "ev" ? it.e.created_at : ""
      const dl = dayLabel(ts)
      if (dl !== day) {
        out.push({ k: "day", label: dl, key: ts })
        day = dl
      }
      if (it.k === "msg" && it.m.conversation_id) {
        const last = out[out.length - 1]
        if (last?.k === "conv" && last.conv === it.m.conversation_id) last.msgs.push(it.m)
        else out.push({ k: "conv", conv: it.m.conversation_id, msgs: [it.m] })
      } else out.push(it)
    }
    return out
  }, [msgs, events, channelId, noMore])

  // pastga yopishish: yangi xabar kelganda, foydalanuvchi pastda bo'lsa
  useLayoutEffect(() => {
    const el = ref.current
    if (!el) return
    if (prevHeight.current && !stick.current && el.scrollTop < 50) {
      el.scrollTop = el.scrollHeight - prevHeight.current          // eski xabarlar yuklanganda joyida qolish
    } else if (stick.current) {
      el.scrollTop = el.scrollHeight
    }
    prevHeight.current = el.scrollHeight
  }, [blocks])

  useLayoutEffect(() => {
    stick.current = true
    setNoMore(false)
    const m = /[?&]m=(\d+)/.exec(location.hash)
    if (m) setTimeout(() => scrollToMsg(Number(m[1])), 300)
  }, [addr])

  const onScroll = () => {
    const el = ref.current!
    stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80
  }

  const renderMsg = (m: Message, i: number, arr: Message[]) => {
    const prev = arr[i - 1]
    const compact =
      !!prev &&
      prev.author.id === m.author.id &&
      !m.reply_to &&
      new Date(m.created_at).getTime() - new Date(prev.created_at).getTime() < 5 * 60_000
    return (
      <MessageRow
        key={m.id}
        m={m}
        compact={compact}
        parent={m.reply_to ? byId.get(m.reply_to) : undefined}
        onReply={onReply}
        isMention={m.mentions.includes(me.name)}
      />
    )
  }

  // ketma-ket xabarlar (conv bloklaridan tashqari) uchun compact hisoblash
  let run: Message[] = []
  return (
    <div ref={ref} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto py-2">
      <div className="flex justify-center py-2">
        {noMore || msgs.length < 50 ? (
          <span className="text-xs text-muted-foreground">{msgs.length ? "Kanal boshi" : "Hali xabar yo'q — birinchi bo'lib yozing"}</span>
        ) : (
          <Button
            variant="ghost"
            size="sm"
            onClick={async () => {
              stick.current = false
              if (!(await onLoadOlder())) setNoMore(true)
            }}
          >
            Oldingi xabarlar
          </Button>
        )}
      </div>
      {blocks.map((b) => {
        if (b.k === "day") {
          run = []
          return (
            <div key={`d-${b.key}`} className="sticky top-0 z-10 my-2 flex justify-center">
              <span className="rounded-full border bg-background px-3 py-0.5 text-xs font-medium text-muted-foreground shadow-xs">
                {b.label}
              </span>
            </div>
          )
        }
        if (b.k === "ev") {
          run = []
          return <EventRow key={`e-${b.e.id}`} e={b.e} />
        }
        if (b.k === "conv") {
          run = []
          return <ConvBlock key={`c-${b.conv}-${b.msgs[0].id}`} convId={b.conv} msgs={b.msgs} render={renderMsg} />
        }
        run.push(b.m)
        return renderMsg(b.m, run.length - 1, run)
      })}
    </div>
  )
}
