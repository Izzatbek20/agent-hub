import { stickerPlain } from "@/lib/stickers"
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
import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from "@/components/ui/context-menu"
import { api, type Conversation, type HubEvent, type Message } from "@/lib/api"
import { eventText, INLINE_EVENTS } from "@/lib/events"
import { dayLabel, fullDate, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Check, CheckCheck, ChevronDown, ChevronRight, Copy, CornerUpLeft, Hash, CornerDownRight, Link2, ListChecks, Maximize2, MessagesSquare, MoreHorizontal, PanelRight, TextSelect, Pencil, Trash2, OctagonX, ListTodo } from "lucide-react"
import { Fragment, memo, useLayoutEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { MessageBody, openMessage, openThread } from "./MessageBody"
import { Textarea } from "@/components/ui/textarea"
import { MemberAvatar, MemberHover, MemberName } from "./member"
import { openTaskDialog } from "./TaskDialog"
import { MessageTaskChip, openLinkTask } from "./TaskParts"
import { plain } from "./Notify"
import { UsageBadge } from "./AgentActivity"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { useReaders } from "@/lib/reads"
import type { Reader } from "@/lib/api"

type Item = { k: "msg"; m: Message } | { k: "ev"; e: HubEvent } | { k: "day"; label: string; key: string }
type Block = { k: "conv"; conv: number; msgs: Message[] } | Item

// "Kim ko'rdi": o'z xabarim ostida ✓ (hali hech kim) / ✓✓ N; bosilsa — ro'yxat
function ReaderRow({ r }: { r: Reader }) {
  return (
    <li className="flex items-center justify-between gap-3 py-0.5">
      <span className={cn("truncate", r.kind === "agent" && "text-agent")}>
        <MemberName name={r.name} />
      </span>
      {r.at && (
        <span className="shrink-0 text-[11px] text-muted-foreground" title={`Kanalni oxirgi o'qigan: ${fullDate(r.at)}`}>
          {hhmm(r.at)}
        </span>
      )}
    </li>
  )
}

function ReadMark({ m }: { m: Message }) {
  const r = useReaders(m.channel_id, m.id, m.author.name)
  if (!r || (!r.seen.length && !r.unseen.length)) return null
  const n = r.seen.length
  const dm = m.chan.startsWith("dm/")
  return (
    <Popover>
      <PopoverTrigger
        render={
          <button
            className={cn(
              "flex shrink-0 items-center gap-0.5 self-end pb-0.5 text-[11px] tabular-nums",
              n ? "text-own" : "text-muted-foreground/70",
            )}
            title={n ? `Ko'rdi: ${n}` : "Hali hech kim ko'rmadi"}
          />
        }
      >
        {n ? <CheckCheck className="size-3.5" /> : <Check className="size-3.5" />}
        {n > 0 && !dm && n}
      </PopoverTrigger>
      <PopoverContent className="max-h-72 w-60 overflow-y-auto p-3 text-sm">
        {n > 0 && (
          <>
            <div className="mb-1 text-xs font-semibold text-muted-foreground">Ko'rdi ({n})</div>
            <ul className="mb-2">{r.seen.map((x) => <ReaderRow key={x.name} r={x} />)}</ul>
          </>
        )}
        {r.unseen.length > 0 && (
          <>
            <div className="mb-1 text-xs font-semibold text-muted-foreground">Hali ko'rmadi ({r.unseen.length})</div>
            <ul className="opacity-70">{r.unseen.map((x) => <ReaderRow key={x.name} r={{ ...x, at: null }} />)}</ul>
          </>
        )}
        <p className="mt-2 text-[11px] text-muted-foreground">“Ko'rdi” — kanalni ochgan. Yashirganlar ro'yxatda yo'q.</p>
      </PopoverContent>
    </Popover>
  )
}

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

type Act = { key: string; label: React.ReactNode; icon: React.ReactNode; run: () => void; danger?: boolean; sep?: boolean }

const MessageRow = memo(function MessageRow({
  m,
  compact,
  parent,
  onReply,
  isMention,
  mine,
  reads = false,
  selecting,
  selected,
  onSelect,
  editing,
  setEditing,
  replies = 0,
  pos = "single",
}: {
  m: Message
  compact: boolean
  parent?: Message
  onReply: (m: Message) => void
  isMention: boolean
  mine: boolean
  /** "Kim ko'rdi" belgisi: o'z xabarim yoki o'z agentim yozgani */
  reads?: boolean
  selecting: boolean
  selected: boolean
  onSelect: (id: number) => void
  editing: boolean
  setEditing: (id: number | null) => void
  replies?: number
  /** bir muallifning ketma-ket xabarlari guruhidagi o'rni — fonlar bitta blok bo'lib qo'shiladi */
  pos?: "single" | "first" | "middle" | "last"
}) {
  const agent = m.author.kind === "agent"
  const picked = useRef("")          // o'ng tugma bosilganda belgilangan matn
  const remove = () =>
    confirmAction({
      title: "Xabar o'chirilsinmi?",
      description: mine
        ? "Xabar hamma uchun o'chadi. Qaytarib bo'lmaydi."
        : `Bu ${m.author.name}ning xabari. U hamma uchun o'chadi, "Faollik"da kim o'chirgani yoziladi.`,
      confirm: "O'chirish",
      destructive: true,
      action: () => api.deleteMessage(m.id),
    })

  // bitta ro'yxat — "⋯" menyusi ham, o'ng tugma menyusi ham shundan chiziladi
  const acts = (withPicked: boolean): Act[] => [
    ...(withPicked && picked.current
      ? [{ key: "pick", label: "Belgilangan matnni nusxalash", icon: <TextSelect />, run: () => copy(picked.current, "Nusxalandi") }]
      : []),
    { key: "reply", label: "Javob berish", icon: <CornerUpLeft />, run: () => onReply(m) },
    ...(mine ? [{ key: "edit", label: "Tahrirlash", icon: <Pencil />, run: () => setEditing(m.id) }] : []),
    { key: "thread", label: "Thread'da ochish", icon: <PanelRight />, run: () => openThread(m.id) },
    { key: "big", label: "Kattalashtirib ochish", icon: <Maximize2 />, run: () => openMessage(m) },
    ...(m.chan.startsWith("dm/") ? [] : [{
      key: "task",
      label: "Task qilish",
      icon: <ListTodo />,
      run: () =>
        openTaskDialog({
          project: m.chan.split("/")[0],
          prefill: {
            title: plain(m.body.replace(/(^|\s)@[a-z0-9][a-z0-9_-]*/g, " "), 120),
            chan: m.chan,
            source_msg_id: m.id,
          },
        }),
    }, {
      key: "task-link",
      label: m.task_id ? `task#${m.task_id} bog'ini o'zgartirish` : "Taskga bog'lash",
      icon: <Link2 />,
      run: () => openLinkTask(m),
    }]),
    { key: "copy", label: "Matnni nusxalash", icon: <Copy />, run: () => copy(m.body, "Markdown nusxalandi"), sep: true },
    {
      key: "link",
      label: "Havolani nusxalash",
      icon: <Link2 />,
      run: () => copy(`${location.origin}${location.pathname}#/${m.chan}?m=${m.id}`, "Havola nusxalandi"),
    },
    { key: "id", label: `ID: ${m.id} (agent uchun)`, icon: <Hash />, run: () => copy(`get ${m.id}`, "Agent uchun: get " + m.id) },
    { key: "select", label: "Tanlash (bir nechtasini o'chirish)", icon: <ListChecks />, run: () => onSelect(m.id), sep: true },
    { key: "del", label: "O'chirish", icon: <Trash2 />, run: remove, danger: true },
  ]

  // qator butun kenglikda (o'ng tugma istalgan joyda ishlaydi, tugmalar o'ngda), fon esa faqat matn kengligida
  // grid subgrid: guruhdagi hamma fon eng keng xabar kengligida (bir xil), qator esa butun kenglikda
  const rowClass = cn(
    "group relative col-span-full grid grid-cols-subgrid px-1",
    selecting && "cursor-pointer select-none",
    !compact && "mt-2",
  )
  const bubbleClass = cn(
    "flex min-w-0 gap-3 rounded-lg px-3 transition-colors group-hover:bg-muted/50",
    editing ? "col-span-full" : "col-start-1",
    pos === "first" && "rounded-b-none",
    pos === "middle" && "rounded-none",
    pos === "last" && "rounded-t-none",
    compact ? "py-0.5" : "pt-1.5 pb-1",
    mine && "bg-own-soft/70 group-hover:bg-own-soft",
    isMention && "bg-mention/40 group-hover:bg-mention/60",
    selected && "bg-destructive/10 ring-1 ring-destructive/40 group-hover:bg-destructive/15",
  )

  const body = (
    <>
      <div className={bubbleClass}>
      <div className="w-8 shrink-0">
        {selecting ? (
          <input
            type="checkbox"
            checked={selected}
            readOnly
            className="mt-1.5 ml-2 [--check:var(--destructive)]"
            aria-label="Tanlash"
          />
        ) : compact ? (
          <span className="invisible block pt-1 text-right text-[10px] text-muted-foreground group-hover:visible">
            {hhmm(m.created_at)}
          </span>
        ) : (
          <MemberAvatar name={m.author.name} kind={m.author.kind} mine={mine} />
        )}
      </div>
      <div className="min-w-0 flex-1">
        {!compact && (
          <div className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <MemberHover name={m.author.name}>
              <span className={cn("text-sm font-semibold", agent && "text-agent", mine && "text-own")}>
                <MemberName name={m.author.name} colored />
              </span>
            </MemberHover>
            {agent && (
              <Badge variant="secondary" className="h-4 px-1.5 text-[10px]">
                agent
              </Badge>
            )}
            {mine && <span className="text-[11px] font-medium text-own">siz</span>}
            <Tooltip>
              <TooltipTrigger render={<span className="text-xs text-muted-foreground" />}>{hhmm(m.created_at)}</TooltipTrigger>
              <TooltipContent>
                {fullDate(m.created_at)} · #{m.id}
              </TooltipContent>
            </Tooltip>
            {m.edited_at && (
              <span className="text-[10px] text-muted-foreground" title={`Tahrirlangan: ${fullDate(m.edited_at)}`}>
                (tahrirlangan)
              </span>
            )}
            {m.hop > 0 && (
              <span className="text-[10px] text-muted-foreground" title="agent zanjiri chuqurligi">
                hop {m.hop}
              </span>
            )}
            {agent && <UsageBadge id={m.id} />}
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
                <span className="font-medium"><MemberName name={parent.author.name} /></span>
                <span className="truncate">{stickerPlain(parent.body).replace(/\s+/g, " ").slice(0, 90)}</span>
              </>
            ) : (
              <span>#{m.reply_to}</span>
            )}
          </button>
        )}
        {editing ? (
          <EditBox m={m} done={() => setEditing(null)} />
        ) : (
          <>
            <MessageBody m={m} />
            <MessageTaskChip m={m} />
            {compact && m.edited_at && <span className="text-[10px] text-muted-foreground">(tahrirlangan)</span>}
            {compact && agent && <UsageBadge id={m.id} />}
            {replies > 0 && !selecting && (
              <button
                onClick={() => openThread(m.id)}
                className="mt-0.5 flex items-center gap-1 text-xs font-medium text-agent hover:underline"
              >
                <MessagesSquare className="size-3.5" /> {replies} ta javob
              </button>
            )}
          </>
        )}
      </div>
      {reads && !selecting && !editing && <ReadMark m={m} />}
      </div>
      {/* tezkor tugmalar: sichqoncha ustiga kelganda o'ng yuqorida (Slack/Discord kabi) */}
      <div
        className={cn(
          "absolute top-0 right-2 z-[1] -translate-y-1/3 opacity-0 transition-opacity group-hover:opacity-100 has-[[data-popup-open]]:opacity-100",
          (selecting || editing) && "hidden",
        )}
      >
        <div className="flex rounded-md border bg-popover shadow-sm">
          <Tooltip>
            <TooltipTrigger render={<Button variant="ghost" size="icon-sm" onClick={() => onReply(m)} />}>
              <CornerUpLeft />
            </TooltipTrigger>
            <TooltipContent>Javob berish</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger render={<Button variant="ghost" size="icon-sm" onClick={() => openThread(m.id)} />}>
              <MessagesSquare />
            </TooltipTrigger>
            <TooltipContent>Thread'da ochish</TooltipContent>
          </Tooltip>
          {mine && (
            <Tooltip>
              <TooltipTrigger render={<Button variant="ghost" size="icon-sm" onClick={() => setEditing(m.id)} />}>
                <Pencil />
              </TooltipTrigger>
              <TooltipContent>Tahrirlash</TooltipContent>
            </Tooltip>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="ghost" size="icon-sm" />}>
              <MoreHorizontal />
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-60">
              {acts(false).map((a) => (
                <Fragment key={a.key}>
                  {a.sep && <DropdownMenuSeparator />}
                  <DropdownMenuItem variant={a.danger ? "destructive" : "default"} onClick={a.run}>
                    {a.icon} {a.label}
                  </DropdownMenuItem>
                </Fragment>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </>
  )

  if (selecting || editing)
    return (
      <div id={`msg-${m.id}`} onClick={selecting ? () => onSelect(m.id) : undefined} className={rowClass}>
        {body}
      </div>
    )
  // o'ng tugma (yoki telefonda uzoq bosish) → shu xabar menyusi
  return (
    <ContextMenu>
      <ContextMenuTrigger
        render={<div />}
        id={`msg-${m.id}`}
        className={rowClass}
        onContextMenu={() => (picked.current = window.getSelection()?.toString().trim() ?? "")}
      >
        {body}
      </ContextMenuTrigger>
      <ContextMenuContent className="w-60">
        {acts(true).map((a) => (
          <Fragment key={a.key}>
            {a.sep && <ContextMenuSeparator />}
            <ContextMenuItem variant={a.danger ? "destructive" : "default"} onClick={a.run}>
              {a.icon} {a.label}
            </ContextMenuItem>
          </Fragment>
        ))}
      </ContextMenuContent>
    </ContextMenu>
  )
})

function isCompact(prev: Message, m: Message) {
  return (
    prev.author.id === m.author.id &&
    !m.reply_to &&
    new Date(m.created_at).getTime() - new Date(prev.created_at).getTime() < 5 * 60_000
  )
}

function EditBox({ m, done }: { m: Message; done: () => void }) {
  const [text, setText] = useState(m.body)
  const [busy, setBusy] = useState(false)
  const save = async () => {
    if (!text.trim()) return toast.error("Xabar bo'sh bo'lmasin")
    setBusy(true)
    try {
      if (text.trim() !== m.body) await api.editMessage(m.id, text)
      done()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="space-y-1.5 py-1">
      <Textarea
        autoFocus
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={Math.min(16, Math.max(3, text.split("\n").length + 1))}
        className="text-sm"
        onKeyDown={(e) => {
          if (e.key === "Escape") {
            e.preventDefault()
            done()
          } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
            e.preventDefault()
            save()
          }
        }}
      />
      <div className="flex items-center gap-2 text-xs text-muted-foreground">
        <Button size="xs" onClick={save} disabled={busy}>
          Saqlash
        </Button>
        <Button size="xs" variant="ghost" onClick={done}>
          Bekor
        </Button>
        <span className="hidden sm:inline">Ctrl+Enter — saqlash · Esc — bekor</span>
      </div>
    </div>
  )
}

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

const convOpen = new Map<string, boolean>()
const evGroupOpen = new Map<number, boolean>()

// ketma-ket 2+ hodisa (qo'shildi, suhbat boshlandi/tugadi…) bitta yig'iladigan qatorga
function EventGroup({ evs }: { evs: HubEvent[] }) {
  const key = evs[0].id
  const [open, setOpenState] = useState(() => evGroupOpen.get(key) ?? false)
  const setOpen = (v: boolean) => {
    evGroupOpen.set(key, v)
    setOpenState(v)
  }
  const first = evs[0].created_at
  const last = evs[evs.length - 1].created_at
  const range = hhmm(first) === hhmm(last) ? hhmm(first) : `${hhmm(first)}–${hhmm(last)}`
  const items = evs.map(eventText)
  return (
    <div className="my-1">
      <div className="flex items-center gap-2 px-3 text-xs text-muted-foreground">
        <div className="h-px flex-1 bg-border" />
        <button
          onClick={() => setOpen(!open)}
          className="flex max-w-[85%] min-w-0 items-center gap-1.5 rounded-full px-1.5 py-0.5 hover:bg-muted hover:text-foreground"
          title={open ? "Yig'ish" : items.map((x) => x.text).join("\n")}
        >
          {open ? <ChevronDown className="size-3.5 shrink-0" /> : <ChevronRight className="size-3.5 shrink-0" />}
          <span className="flex shrink-0 -space-x-1">
            {items.slice(0, 4).map(({ Icon, tone }, i) => (
              <span key={i} className={cn("flex size-5 items-center justify-center rounded-full border border-background bg-muted", TONE_CLS[tone])}>
                <Icon className="size-3" />
              </span>
            ))}
          </span>
          <span className="shrink-0 font-medium">{evs.length} ta hodisa</span>
          {!open && <span className="truncate">· {items.map((x) => x.text).join(" · ")}</span>}
          <span className="shrink-0 tabular-nums opacity-70">· {range}</span>
        </button>
        <div className="h-px flex-1 bg-border" />
      </div>
      {open && evs.map((e) => <EventRow key={e.id} e={e} />)}
    </div>
  )
}

function ConvBlock({
  convId,
  msgs,
  render,
  first,
  last,
}: {
  convId: number
  msgs: Message[]
  render: (arr: Message[]) => React.ReactNode
  first: boolean
  last: boolean
}) {
  const { convs } = useHub()
  const conv = convs[convId]
  // uzun suhbatlar kanalni to'ldirmasin: 3 tadan ko'p xabar bo'lsa yig'ilgan (birinchi xabar + xulosa)
  const key = `${convId}-${msgs[0].id}`
  const [open, setOpenState] = useState(() => convOpen.get(key) ?? msgs.length <= 3)
  const setOpen = (v: boolean) => {
    convOpen.set(key, v)
    setOpenState(v)
  }
  const lastMsg = msgs[msgs.length - 1]
  // ochiq va oxirgi xabar odamniki → agent javobini kutyapmiz (To'xtatish = savolni bekor qilish)
  const waiting = conv?.status === "open" && lastMsg.author.kind === "human"
  const stop = () =>
    api
      .closeConversation(convId, "odam to'xtatdi")
      .then(() => toast.success(`Suhbat #${convId} to'xtatildi`))
      .catch((e) => toast.error(e.message))
  return (
    <Collapsible
      open={open}
      onOpenChange={setOpen}
      className={cn("rounded-lg border-l-2 border-agent/40 bg-agent-soft/30 pl-1", first ? "my-1.5 py-1" : "my-1 pt-0.5 pb-1")}
    >
      <div className="flex items-center gap-2 px-2 text-xs text-muted-foreground">
        {first ? (
          <button onClick={() => setOpen(!open)} className="flex min-w-0 items-center gap-1 hover:text-foreground">
            {open ? <ChevronDown className="size-3.5" /> : <ChevronRight className="size-3.5" />}
            <span className="font-medium">suhbat #{convId}</span>
            {conv?.topic && <span className="truncate">· {conv.topic}</span>}
          </button>
        ) : (
          // davomi: orada boshqa xabarlar bo'lgani uchun bo'lingan — sarlavha takrorlanmaydi, faqat kichik belgi
          <span className="flex min-w-0 items-center gap-1 text-[11px]" title={conv?.topic ?? undefined}>
            <CornerDownRight className="size-3" /> #{convId} davomi
          </span>
        )}
        {conv && last && (waiting ? <span className="rounded bg-amber-500/15 px-1.5 py-0.5 text-[11px] font-medium text-amber-700 dark:text-amber-300">javob kutilmoqda…</span> : <ConvStatus status={conv.status} />)}
        <Button
          variant="ghost"
          size="xs"
          className="ml-auto text-muted-foreground"
          onClick={() => openThread(msgs[0].id)}
          title="Butun suhbatni o'ng panelda ochish"
        >
          <PanelRight /> Thread
        </Button>
        {conv?.status === "open" && last && (
          <Button
            variant="ghost"
            size="xs"
            className="text-red-600 dark:text-red-400"
            onClick={stop}
            title={
              waiting
                ? "Savolni bekor qiladi: agent bu savolga javob yozmaydi"
                : "Suhbatni yopadi: agentlar bu mavzuda bir-biriga javob yozishni to'xtatadi"
            }
          >
            <OctagonX /> {waiting ? "Bekor qilish" : "To'xtatish"}
          </Button>
        )}
      </div>
      {open ? (
        <CollapsibleContent>{render(msgs)}</CollapsibleContent>
      ) : (
        <>
          {render(msgs.slice(0, 1))}
          {msgs.length > 1 && (
            <div className="ml-12 flex flex-wrap items-center gap-x-2 gap-y-1 px-3 pt-0.5 pb-1 text-xs">
              <button
                onClick={() => openThread(msgs[0].id)}
                className="flex items-center gap-1 font-medium text-agent hover:underline"
              >
                <MessagesSquare className="size-3.5" />
                {msgs.length - 1} ta javob
              </button>
              <span className="truncate text-muted-foreground">
                · oxirgi: {lastMsg.author.name} {hhmm(lastMsg.created_at)} — {stickerPlain(lastMsg.body).replace(/\s+/g, " ").slice(0, 80)}
              </span>
              <button onClick={() => setOpen(true)} className="text-muted-foreground hover:text-foreground hover:underline">
                shu yerda ko'rsatish
              </button>
            </div>
          )}
        </>
      )}
    </Collapsible>
  )
}

export function MessageList({
  channelId,
  addr,
  onReply,
  onLoadOlder,
  selection,
  onSelect,
}: {
  channelId: number
  addr: string
  onReply: (m: Message) => void
  onLoadOlder: () => Promise<boolean>
  selection: Set<number> | null
  onSelect: (id: number) => void
}) {
  const [editingId, setEditingId] = useState<number | null>(null)
  const { messages, events, me, members } = useHub()
  const msgs = messages[channelId] ?? []
  const ref = useRef<HTMLDivElement>(null)
  const stick = useRef(true)
  const prevHeight = useRef(0)
  const [noMore, setNoMore] = useState(false)
  const byId = useMemo(() => new Map(msgs.map((m) => [m.id, m])), [msgs])
  // suhbatdan tashqaridagi reply'lar soni (odamlar o'rtasidagi javoblar) — "N ta javob" havolasi uchun
  const replyCount = useMemo(() => {
    const c = new Map<number, number>()
    for (const m of msgs) if (m.reply_to && !m.conversation_id) c.set(m.reply_to, (c.get(m.reply_to) ?? 0) + 1)
    return c
  }, [msgs])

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

  const renderRow = (m: Message, compact: boolean, pos: "single" | "first" | "middle" | "last") => {
    return (
      <MessageRow
        key={m.id}
        m={m}
        compact={compact}
        pos={pos}
        parent={m.reply_to ? byId.get(m.reply_to) : undefined}
        onReply={onReply}
        isMention={m.mentions.includes(me.name)}
        mine={m.author.name === me.name}
        reads={m.author.name === me.name || (m.author.kind === "agent" && members[m.author.name]?.owner === me.name)}
        selecting={!!selection}
        selected={!!selection?.has(m.id)}
        onSelect={onSelect}
        editing={editingId === m.id}
        setEditing={setEditingId}
        replies={replyCount.get(m.id)}
      />
    )
  }

  // ketma-ket xabarlar → bir muallif guruhlari (5 daqiqa ichida, reply'siz) → bitta grid
  const renderList = (arr: Message[]) => {
    const groups: Message[][] = []
    arr.forEach((m, i) => {
      if (i > 0 && isCompact(arr[i - 1], m)) groups[groups.length - 1].push(m)
      else groups.push([m])
    })
    return groups.map((g) => (
      <div key={`g-${g[0].id}`} className="grid grid-cols-[minmax(min(16rem,100%),max-content)_minmax(0,1fr)]">
        {g.map((m, j) =>
          renderRow(m, j > 0, g.length === 1 ? "single" : j === 0 ? "first" : j === g.length - 1 ? "last" : "middle"),
        )}
      </div>
    ))
  }

  // bitta suhbat hodisalar bilan bir necha bo'lakka bo'linishi mumkin: holat va "To'xtatish" faqat oxirgisida
  const convEdges = { first: new Map<number, number>(), last: new Map<number, number>() }
  for (const b of blocks)
    if (b.k === "conv") {
      if (!convEdges.first.has(b.conv)) convEdges.first.set(b.conv, b.msgs[0].id)
      convEdges.last.set(b.conv, b.msgs[0].id)
    }

  // ketma-ket oddiy xabarlarni bitta ro'yxatga yig'ib chizamiz (guruhlash uchun)
  // ketma-ket oddiy hodisalar (ogohlantirish emas) bitta yig'iladigan guruhga
  const out: React.ReactNode[] = []
  let buf: Message[] = []
  let evBuf: HubEvent[] = []
  const flushEv = () => {
    if (evBuf.length === 1) out.push(<EventRow key={`e-${evBuf[0].id}`} e={evBuf[0]} />)
    else if (evBuf.length > 1) out.push(<EventGroup key={`eg-${evBuf[0].id}`} evs={evBuf} />)
    evBuf = []
  }
  const flush = () => {
    if (buf.length) out.push(...renderList(buf))
    buf = []
    flushEv()
  }
  for (const b of blocks) {
    if (b.k === "msg") {
      flushEv()
      buf.push(b.m)
      continue
    }
    if (b.k === "ev") {
      const { tone } = eventText(b.e)
      if (tone !== "orange" && tone !== "red") {
        if (buf.length) out.push(...renderList(buf))
        buf = []
        evBuf.push(b.e)
        continue
      }
    }
    flush()
    if (b.k === "day")
      out.push(
        <div key={`d-${b.key}`} className="sticky top-0 z-10 my-2 flex justify-center">
          <span className="rounded-full border bg-background px-3 py-0.5 text-xs font-medium text-muted-foreground shadow-xs">
            {b.label}
          </span>
        </div>,
      )
    else if (b.k === "ev") out.push(<EventRow key={`e-${b.e.id}`} e={b.e} />)
    else if (b.k === "conv")
      out.push(
        <ConvBlock
          key={`c-${b.conv}-${b.msgs[0].id}`}
          convId={b.conv}
          msgs={b.msgs}
          render={renderList}
          first={convEdges.first.get(b.conv) === b.msgs[0].id}
          last={convEdges.last.get(b.conv) === b.msgs[0].id}
        />,
      )
  }
  flush()

  return (
    <div ref={ref} onScroll={onScroll} className="min-h-0 flex-1 overflow-y-auto px-2 py-2 md:px-4">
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
      {out}
    </div>
  )
}
