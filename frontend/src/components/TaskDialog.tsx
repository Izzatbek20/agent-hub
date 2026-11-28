// Task kartasi (Trello uslubida): nomi va tavsifi joyida tahrirlanadi, o'ngdagi maydonlar o'zgarishi bilan saqlanadi.
// Yangi task ham shu oynada (pastdagi "Yaratish" bilan). Istalgan joydan: openTaskDialog({ project?, task?, prefill? })
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { api, type Kind, type Message, type Task, type TaskInput, type TaskPriority, type TaskStatus } from "@/lib/api"
import { eventText, STATUS_UZ } from "@/lib/events"
import { ago, dayLabel, fullDate, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { AlignLeft, CalendarClock, ExternalLink, MessagesSquare, Copy, Flag, FolderKanban, Hash, History, ListTodo, PenLine, Trash2, User, X } from "lucide-react"
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { Markdown } from "./Markdown"
import { displayName, MemberAvatar, MemberName } from "./member"
import { MessageBody } from "./MessageBody"
import { openChannel } from "./Notify"

type Open = { project?: string | null; task?: Task; prefill?: TaskInput }

export const openTaskDialog = (o: Open) => window.dispatchEvent(new CustomEvent("ah:task-open", { detail: o }))

export const STATUSES: TaskStatus[] = ["todo", "doing", "review", "done", "cancelled"]
export const PRIORITY_UZ: Record<TaskPriority, string> = { high: "Muhim", normal: "Oddiy", low: "Past" }
/** Muhim — qizil, Oddiy — ko'k, Past — eng xira kulrang (pastroq muhimlik ko'zga kamroq tashlanadi). */
export const PRIORITY_COLOR: Record<TaskPriority, string> = { high: "bg-red-500", normal: "bg-sky-500", low: "bg-muted-foreground/35" }
export const STATUS_CLS: Record<TaskStatus, string> = {
  todo: "bg-muted text-muted-foreground",
  doing: "bg-primary/15 text-primary",
  review: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  done: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  cancelled: "bg-muted text-muted-foreground line-through",
}

export const SELECT_CLS =
  "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30 [&_option]:bg-popover [&_option]:text-popover-foreground"

/** Task qaysi xabardan yaratilgan bo'lsa — o'sha yozishma (suhbat yoki javoblar zanjiri) va chatga o'tish. */
function SourceChat({ msgId, onGo }: { msgId: number; onGo: () => void }) {
  const { me } = useHub()
  const [msgs, setMsgs] = useState<Message[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setMsgs(null)
    setError(null)
    api
      .thread(msgId)
      .then((r) => setMsgs(r.messages))
      .catch((e) => setError(/topilmadi/.test(e.message) ? "Bu xabar chatdan o'chirilgan." : e.message))
  }, [msgId])

  // asl xabarga aylantirish (uzun suhbatda)
  useEffect(() => {
    if (!msgs || !box.current) return
    const el = box.current.querySelector<HTMLElement>(`[data-src="1"]`)
    if (el) box.current.scrollTop = el.offsetTop - 8
  }, [msgs])

  const chan = msgs?.find((m) => m.id === msgId)?.chan ?? msgs?.[0]?.chan
  const go = () => {
    if (!chan) return
    openChannel(chan, msgId)
    onGo()
  }

  return (
    <section className="grid min-w-0 gap-2">
      <div className="flex items-center gap-2 text-sm font-semibold">
        <MessagesSquare className="size-4 text-muted-foreground" /> Chatdagi yozishma
        {chan && <span className="truncate text-xs font-normal text-muted-foreground">#{chan}</span>}
        {chan && (
          <Button size="xs" variant="secondary" className="ml-auto" onClick={go}>
            <ExternalLink /> Chatda ochish
          </Button>
        )}
      </div>
      {error ? (
        <div className="rounded-lg bg-muted/60 px-3 py-2 text-sm text-muted-foreground">{error}</div>
      ) : !msgs ? (
        <div className="rounded-lg bg-muted/40 px-3 py-2 text-sm text-muted-foreground">Yuklanmoqda…</div>
      ) : (
        <div ref={box} className="relative max-h-96 min-w-0 overflow-y-auto rounded-lg border">
          {msgs.map((m, i) => {
            const newDay = i === 0 || dayLabel(m.created_at) !== dayLabel(msgs[i - 1].created_at)
            const src = m.id === msgId
            return (
              <div key={m.id} data-src={src ? "1" : undefined}>
                {newDay && (
                  <div className="px-3 pt-2 text-[11px] font-medium text-muted-foreground">{dayLabel(m.created_at)}</div>
                )}
                <div className={cn("flex gap-2.5 px-3 py-2", src && "bg-primary/[0.06] shadow-[inset_2px_0_0_var(--primary)]")}>
                  <MemberAvatar name={m.author.name} kind={m.author.kind} size="sm" mine={m.author.name === me?.name} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-baseline gap-2">
                      <span className={cn("text-sm font-semibold", m.author.kind === "agent" && "text-agent")}>
                        <MemberName name={m.author.name} />
                      </span>
                      <span className="text-xs text-muted-foreground">{hhmm(m.created_at)}</span>
                      {src && <span className="text-[10px] font-medium text-primary">task shu xabardan</span>}
                    </div>
                    <MessageBody m={m} />
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}

/** Kim yozdi / kim qiladi — avatar bilan. */
export function Who({ label, m, size = "sm" }: { label?: string; m: { name: string; kind: Kind } | null; size?: "sm" | "default" }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      {label && <span className="text-muted-foreground">{label}:</span>}
      {m ? (
        <>
          <MemberAvatar name={m.name} kind={m.kind} size={size} />
          <span className="truncate font-medium"><MemberName name={m.name} /></span>
        </>
      ) : (
        <span className="text-muted-foreground italic">hech kim</span>
      )}
    </span>
  )
}

function Prop({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="grid gap-1">
      <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground [&_svg]:size-3.5">
        {icon}
        {label}
      </div>
      {children}
    </div>
  )
}

type Draft = { title: string; body: string; assignee: string; priority: TaskPriority; status: TaskStatus; due: string; chan: string; project: string }

const fromTask = (t: Task): Draft => ({
  title: t.title,
  body: t.body ?? "",
  assignee: t.assignee?.name ?? "",
  priority: t.priority,
  status: t.status,
  due: t.due ?? "",
  chan: t.chan ?? "",
  project: t.project,
})

export function TaskDialogHost() {
  const { tree, members, me, events } = useHub()
  const [open, setOpen] = useState<Open | null>(null)
  const [task, setTask] = useState<Task | null>(null) // tahrirlash rejimi (bo'lmasa — yangi task)
  const [d, setD] = useState<Draft | null>(null)
  const [editTitle, setEditTitle] = useState(false)
  const [editBody, setEditBody] = useState(false)
  const [bodyDraft, setBodyDraft] = useState("")
  const [busy, setBusy] = useState(false)
  const titleRef = useRef<HTMLTextAreaElement>(null)

  const projects = useMemo(() => tree.filter((p) => p.slug !== "dm"), [tree])

  useEffect(() => {
    const on = (e: Event) => {
      const o = (e as CustomEvent<Open>).detail
      const p = o.prefill ?? {}
      setOpen(o)
      setTask(o.task ?? null)
      setEditTitle(!o.task)
      setEditBody(!o.task && !!p.body)
      setBodyDraft(p.body ?? "")
      setD(
        o.task
          ? fromTask(o.task)
          : {
              title: p.title ?? "",
              body: p.body ?? "",
              assignee: p.assignee ?? "",
              priority: p.priority ?? "normal",
              status: p.status ?? "todo",
              due: p.due ?? "",
              chan: p.chan ?? "",
              project: o.project ?? lastProject() ?? "",
            },
      )
    }
    window.addEventListener("ah:task-open", on)
    return () => window.removeEventListener("ah:task-open", on)
  }, [])

  // ochiq taskni boshqa birov (agent) o'zgartirsa — yangilanadi
  useEffect(() => {
    const on = (e: Event) => {
      const p = (e as CustomEvent<{ task: Task; deleted?: boolean }>).detail
      setTask((cur) => {
        if (!cur || cur.id !== p.task.id) return cur
        if (p.deleted) {
          toast.info("Bu task o'chirildi")
          setOpen(null)
          return null
        }
        setD((x) => (x ? { ...fromTask(p.task), title: editTitle ? x.title : p.task.title } : x))
        return p.task
      })
    }
    window.addEventListener("ah:task", on)
    return () => window.removeEventListener("ah:task", on)
  }, [editTitle])

  useEffect(() => {
    if (editTitle) setTimeout(() => titleRef.current?.focus(), 30)
  }, [editTitle])

  const people = useMemo(() => {
    const list = Object.values(members).sort((a, b) => a.name.localeCompare(b.name))
    return { humans: list.filter((m) => m.kind === "human"), agents: list.filter((m) => m.kind === "agent") }
  }, [members])

  const history = useMemo(
    () => (task ? events.filter((e) => e.type.startsWith("task.") && e.data.task === task.id).slice(-15).reverse() : []),
    [events, task],
  )

  if (!open || !d) return null
  const project = tree.find((p) => p.slug === d.project)
  const channels = (project?.channels ?? []).filter((c) => !c.archived || c.addr === d.chan)
  const close = () => setOpen(null)

  /** Tahrirlashda — darhol serverga; yangi taskda — faqat qoralamaga. */
  const commit = async (patch: Partial<Draft>) => {
    setD((x) => (x ? { ...x, ...patch } : x))
    if (!task) return
    const body: TaskInput = {}
    if (patch.title !== undefined) body.title = patch.title.trim()
    if (patch.body !== undefined) body.body = patch.body.trim() || null
    if (patch.assignee !== undefined) body.assignee = patch.assignee || null
    if (patch.priority !== undefined) body.priority = patch.priority
    if (patch.status !== undefined) body.status = patch.status
    if (patch.due !== undefined) body.due = patch.due || null
    if (patch.chan !== undefined) body.chan = patch.chan || null
    try {
      setTask(await api.updateTask(task.id, body))
    } catch (e: any) {
      toast.error(e.message)
      setD(fromTask(task))
    }
  }

  const saveTitle = () => {
    setEditTitle(false)
    const v = d.title.replace(/\s+/g, " ").trim()
    if (!task) return setD({ ...d, title: v })
    if (!v) return setD({ ...d, title: task.title })
    if (v !== task.title) commit({ title: v })
  }
  const saveBody = () => {
    setEditBody(false)
    commit({ body: bodyDraft })
  }

  const create = async () => {
    const title = d.title.replace(/\s+/g, " ").trim()
    if (!title || !d.project) return
    setBusy(true)
    try {
      const r = await api.createTask(d.project, {
        title,
        body: (editBody ? bodyDraft : d.body).trim() || null,
        assignee: d.assignee || null,
        priority: d.priority,
        status: d.status,
        due: d.due || null,
        chan: d.chan || null,
        source_msg_id: open.prefill?.source_msg_id ?? null,
      })
      saveLastProject(d.project)
      toast.success(`task#${r.id} yaratildi` + (r.assignee ? ` — ${r.assignee.name} qiladi` : ""))
      close()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = () =>
    task &&
    confirmAction({
      title: `task#${task.id} o'chirilsinmi?`,
      description: `"${task.title}" butunlay o'chadi. Qaytarib bo'lmaydi.`,
      confirm: "O'chirish",
      destructive: true,
      action: async () => {
        await api.deleteTask(task.id)
        close()
      },
    })

  const overdue = !!d.due && d.due < new Date().toISOString().slice(0, 10) && !["done", "cancelled"].includes(d.status)

  return (
    <Dialog open onOpenChange={(v) => !v && close()}>
      <DialogContent className="flex max-h-[92vh] flex-col gap-0 overflow-hidden p-0 sm:max-w-3xl" showCloseButton={false}>
        <div className={cn("h-1.5 w-full shrink-0", PRIORITY_COLOR[d.priority])} />
        {/* sarlavha */}
        <div className="flex items-start gap-3 px-5 pt-4 pb-2">
          <ListTodo className="mt-1.5 size-5 shrink-0 text-muted-foreground" />
          <div className="min-w-0 flex-1">
            {editTitle ? (
              <Textarea
                ref={titleRef}
                value={d.title}
                onChange={(e) => setD({ ...d, title: e.target.value })}
                onBlur={saveTitle}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault()
                    if (!task && d.title.trim()) create()
                    else saveTitle()
                  }
                  if (e.key === "Escape" && task) {
                    e.stopPropagation()
                    setD({ ...d, title: task.title })
                    setEditTitle(false)
                  }
                }}
                maxLength={255}
                placeholder="Nima qilish kerak? (masalan: Login sahifasini tuzatish)"
                className="min-h-0 resize-none px-2 py-1 text-lg font-semibold md:text-lg"
                rows={1}
              />
            ) : (
              <DialogTitle
                className="cursor-text rounded-md px-2 py-1 text-lg leading-snug font-semibold break-words hover:bg-muted"
                onClick={() => setEditTitle(true)}
                title="Bosing — tahrirlash"
              >
                {d.title}
              </DialogTitle>
            )}
            <DialogDescription className="flex flex-wrap items-center gap-x-1.5 px-2 pt-1 text-xs">
              {task ? (
                <>
                  <span className="font-mono">task#{task.id}</span>·<span>{project?.name ?? d.project}</span>
                  {d.chan && <span className="text-muted-foreground">› #{d.chan.split("/")[1]}</span>}·
                  <span className={cn("rounded px-1.5 py-0.5 font-medium", STATUS_CLS[d.status])}>{STATUS_UZ[d.status]}</span>
                </>
              ) : (
                "Yangi task — kim yozgani (siz) avtomatik saqlanadi"
              )}
            </DialogDescription>
          </div>
          <Button variant="ghost" size="icon-sm" onClick={close} aria-label="Yopish">
            <X />
          </Button>
        </div>

        <div className="grid min-h-0 flex-1 gap-5 overflow-y-auto px-5 pb-5 sm:grid-cols-[minmax(0,1fr)_13rem]">
          {/* chap: kim, tavsif, tarix */}
          <div className="grid min-w-0 content-start gap-5">
            {task && (
              <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
                <div className="grid gap-1">
                  <span className="text-xs font-medium text-muted-foreground">Kim yozdi</span>
                  <Who m={task.created_by} />
                </div>
                <div className="grid gap-1">
                  <span className="text-xs font-medium text-muted-foreground">Kim qiladi</span>
                  <Who m={task.assignee} />
                </div>
                {d.due && (
                  <div className="grid gap-1">
                    <span className="text-xs font-medium text-muted-foreground">Muddat</span>
                    <span className={cn("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs", overdue ? "bg-destructive/15 text-destructive" : d.status === "done" ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : "bg-muted")}>
                      <CalendarClock className="size-3" /> {d.due}
                      {overdue && " · muddati o'tdi"}
                    </span>
                  </div>
                )}
              </div>
            )}

            <section className="grid min-w-0 gap-2">
              <div className="flex items-center gap-2 text-sm font-semibold">
                <AlignLeft className="size-4 text-muted-foreground" /> Tavsif
                {!editBody && d.body && (
                  <Button
                    size="xs"
                    variant="secondary"
                    className="ml-auto"
                    onClick={() => {
                      setBodyDraft(d.body)
                      setEditBody(true)
                    }}
                  >
                    <PenLine /> Tahrirlash
                  </Button>
                )}
              </div>
              {editBody ? (
                <div className="grid min-w-0 gap-2">
                  <Textarea
                    autoFocus={!!task}
                    value={bodyDraft}
                    onChange={(e) => setBodyDraft(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) task ? saveBody() : create()
                      if (e.key === "Escape" && task) {
                        e.stopPropagation()
                        setEditBody(false)
                      }
                    }}
                    className="max-h-80 min-h-32"
                    placeholder="Talablar, havolalar, qabul qilish shartlari… (markdown)"
                  />
                  {task && (
                    <div className="flex items-center gap-2">
                      <Button size="sm" onClick={saveBody}>
                        Saqlash
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setEditBody(false)}>
                        Bekor qilish
                      </Button>
                      <span className="ml-auto text-xs text-muted-foreground">Ctrl+Enter — saqlash</span>
                    </div>
                  )}
                </div>
              ) : d.body ? (
                <div className="min-w-0 cursor-text rounded-lg px-1 text-sm hover:bg-muted/40" onClick={() => { setBodyDraft(d.body); setEditBody(true) }}>
                  <Markdown text={d.body} />
                </div>
              ) : (
                <button
                  className="rounded-lg bg-muted/60 px-3 py-3 text-left text-sm text-muted-foreground hover:bg-muted"
                  onClick={() => {
                    setBodyDraft("")
                    setEditBody(true)
                  }}
                >
                  Batafsilroq tavsif qo'shing…
                </button>
              )}
            </section>

            {(task?.source_msg_id ?? open.prefill?.source_msg_id) && (
              <SourceChat msgId={(task?.source_msg_id ?? open.prefill?.source_msg_id)!} onGo={close} />
            )}

            {task && (
              <section className="grid min-w-0 gap-2">
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <History className="size-4 text-muted-foreground" /> Tarix
                </div>
                <ul className="grid gap-1.5 text-xs text-muted-foreground">
                  {history.map((e) => (
                    <li key={e.id} className="flex gap-2">
                      <span className="shrink-0 tabular-nums">{ago(e.created_at)}</span>
                      <span className="min-w-0">{eventText(e).text}</span>
                    </li>
                  ))}
                  <li className="flex gap-2">
                    <span className="shrink-0 tabular-nums">{fullDate(task.created_at)}</span>
                    <span>{task.created_by?.name ?? "?"} yaratdi</span>
                  </li>
                </ul>
              </section>
            )}
          </div>

          {/* o'ng: xususiyatlar (o'zgarishi bilan saqlanadi) */}
          <aside className="grid min-w-0 content-start gap-3">
            {!task && (
              <Prop icon={<FolderKanban />} label="Project">
                <select className={SELECT_CLS} value={d.project} onChange={(e) => setD({ ...d, project: e.target.value, chan: "" })}>
                  <option value="" disabled>
                    — tanlang —
                  </option>
                  {projects.map((p) => (
                    <option key={p.id} value={p.slug}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </Prop>
            )}
            <Prop icon={<User />} label="Kim qiladi">
              <select className={SELECT_CLS} value={d.assignee} onChange={(e) => commit({ assignee: e.target.value })}>
                <option value="">— hech kim —</option>
                <optgroup label="Odamlar">
                  {people.humans.map((m) => (
                    <option key={m.id} value={m.name}>
                      {displayName(m)}
                      {m.name === me.name ? " (siz)" : ""}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Agentlar">
                  {people.agents.map((m) => (
                    <option key={m.id} value={m.name}>
                      {displayName(m)}
                    </option>
                  ))}
                </optgroup>
              </select>
              {d.assignee !== me.name && (
                <button className="w-fit text-xs text-primary hover:underline" onClick={() => commit({ assignee: me.name })}>
                  Men qilaman
                </button>
              )}
            </Prop>
            <Prop icon={<ListTodo />} label="Holat">
              <div className="grid grid-cols-2 gap-1">
                {STATUSES.map((s) => (
                  <button
                    key={s}
                    onClick={() => commit({ status: s })}
                    className={cn(
                      "rounded-md px-1.5 py-1 text-xs font-medium transition-colors",
                      d.status === s ? cn(STATUS_CLS[s], "ring-2 ring-ring/60") : "bg-muted/50 text-muted-foreground hover:bg-muted",
                      s === "cancelled" && "col-span-2",
                    )}
                  >
                    {STATUS_UZ[s]}
                  </button>
                ))}
              </div>
            </Prop>
            <Prop icon={<Flag />} label="Muhimlik">
              <div className="grid grid-cols-3 gap-1">
                {(["high", "normal", "low"] as TaskPriority[]).map((p) => (
                  <button
                    key={p}
                    onClick={() => commit({ priority: p })}
                    className={cn(
                      "flex items-center justify-center gap-1 rounded-md px-1 py-1 text-xs",
                      d.priority === p ? "bg-secondary font-medium ring-2 ring-ring/60" : "bg-muted/50 text-muted-foreground hover:bg-muted",
                    )}
                  >
                    <span className={cn("size-1.5 rounded-full", PRIORITY_COLOR[p])} />
                    {PRIORITY_UZ[p]}
                  </button>
                ))}
              </div>
            </Prop>
            <Prop icon={<CalendarClock />} label="Muddat">
              <div className="flex gap-1">
                <Input type="date" value={d.due} onChange={(e) => commit({ due: e.target.value })} className="h-8" />
                {d.due && (
                  <Button size="icon-sm" variant="ghost" onClick={() => commit({ due: "" })} aria-label="Muddatni olib tashlash">
                    <X />
                  </Button>
                )}
              </div>
            </Prop>
            <Prop icon={<Hash />} label="Kanal">
              <select className={SELECT_CLS} value={d.chan} onChange={(e) => commit({ chan: e.target.value })} disabled={!d.project}>
                <option value="">— bog'lanmagan —</option>
                {channels.map((c) => (
                  <option key={c.id} value={c.addr}>
                    #{c.slug}
                  </option>
                ))}
              </select>
            </Prop>

            {task ? (
              <div className="grid gap-1 border-t pt-3">
                <Button
                  size="sm"
                  variant="ghost"
                  className="justify-start"
                  onClick={() =>
                    navigator.clipboard
                      ?.writeText(`${location.origin}${location.pathname}#/${task.project}/~tasks?t=${task.id}`)
                      .then(() => toast.success("Havola nusxalandi"))
                  }
                >
                  <Copy /> Havolani nusxalash
                </Button>
                <Button size="sm" variant="ghost" className="justify-start text-destructive hover:text-destructive" onClick={remove}>
                  <Trash2 /> O'chirish
                </Button>
                <p className="pt-1 text-[11px] text-muted-foreground">
                  O'zgarishlar darhol saqlanadi.
                  {task.updated_at !== task.created_at && ` Oxirgi: ${task.updated_by?.name ?? "?"}, ${ago(task.updated_at)}.`}
                </p>
              </div>
            ) : (
              <div className="grid gap-2 border-t pt-3">
                <Button onClick={create} disabled={busy || !d.title.trim() || !d.project}>
                  Yaratish
                </Button>
                <Button variant="ghost" onClick={close}>
                  Bekor qilish
                </Button>
              </div>
            )}
          </aside>
        </div>
      </DialogContent>
    </Dialog>
  )
}

const LAST = "agenthub.tasks.project"
export function lastProject() {
  try {
    return localStorage.getItem(LAST)
  } catch {
    return null
  }
}
export function saveLastProject(p: string) {
  try {
    localStorage.setItem(LAST, p)
  } catch {
    /* private rejim */
  }
}
