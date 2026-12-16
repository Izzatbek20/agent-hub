// Task qismlari (Backend / Frontend) va taskga bog'langan chat xabarlari.
// - PartsSection: TaskDialog ichida ikki karta — tavsif, kim qiladi, "tayyor" belgisi.
// - LinkedMessages: taskka bog'langan xabarlar (qism bo'yicha filtr, qismni o'zgartirish, ajratish).
// - MessageTaskChip: chatda xabar ostidagi "task#12 · Backend" belgisi.
// - LinkTaskHost / openLinkTask(m): xabar menyusidagi "Taskga bog'lash" oynasi.
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { confirmAction } from "./Confirm"
import { api, type Kind, type Message, type Task, type TaskPart } from "@/lib/api"
import { STATUS_UZ } from "@/lib/events"
import { dayLabel, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { stickerPlain } from "@/lib/stickers"
import { cn } from "@/lib/utils"
import { AlertTriangle, AlignLeft, Check, ChevronDown, ChevronUp, ExternalLink, Layers, Link2, ListTodo, MessagesSquare, MonitorSmartphone, PenLine, Server, Unlink, type LucideIcon } from "lucide-react"
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { displayName, MemberAvatar, MemberName } from "./member"
import { MessageBody } from "./MessageBody"
import { Markdown } from "./Markdown"
import { openChannel, plain } from "./Notify"
import { openTaskDialog, SELECT_CLS, STATUS_CLS } from "./TaskDialog"

export const PARTS: TaskPart[] = ["back", "front"]
/** Taskni kim qiladi: qismlarga bo'lingan bo'lsa — BE/FE ijrochilari (+ umumiy ijrochi, agar ular orasida bo'lmasa), aks holda umumiy ijrochi */
type Doer = { part: TaskPart | null; m: { name: string; kind: Kind } }
export function doersOf(t: Task): Doer[] {
  const out: Doer[] = []
  for (const p of PARTS) {
    const m = t[`${p}_to`]
    if (m) out.push({ part: p, m })
  }
  if (t.assignee && !out.some((x) => x.m.name === t.assignee!.name)) out.unshift({ part: null, m: t.assignee })
  return out
}
export const PART_META: Record<TaskPart, { label: string; short: string; Icon: LucideIcon; chip: string; bar: string; soft: string }> = {
  back: {
    label: "Backend",
    short: "BE",
    Icon: Server,
    chip: "bg-violet-500/12 text-violet-700 dark:text-violet-300",
    bar: "bg-violet-500",
    soft: "border-violet-500/30",
  },
  front: {
    label: "Frontend",
    short: "FE",
    Icon: MonitorSmartphone,
    chip: "bg-sky-500/12 text-sky-700 dark:text-sky-300",
    bar: "bg-sky-500",
    soft: "border-sky-500/30",
  },
}

/** Qism belgisi: Backend / Frontend / Umumiy. */
export function PartTag({ part, className, short }: { part: TaskPart | null | undefined; className?: string; short?: boolean }) {
  if (!part)
    return (
      <span className={cn("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium bg-muted text-muted-foreground", className)}>
        <Layers className="size-3" />
        {short ? "UM" : "Umumiy"}
      </span>
    )
  const p = PART_META[part]
  return (
    <span className={cn("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-medium", p.chip, className)}>
      <p.Icon className="size-3" />
      {short ? p.short : p.label}
    </span>
  )
}

export async function openTaskById(id: number) {
  try {
    openTaskDialog({ task: await api.task(id) })
  } catch (e: any) {
    toast.error(/topilmadi/.test(e.message) ? `task#${id} o'chirilgan` : e.message)
  }
}

/** Chatda xabar ostida: qaysi taskga (va qismiga) tegishli. Bosilsa — task ochiladi. */
export function MessageTaskChip({ m }: { m: Message }) {
  const { openTasks } = useHub()
  if (!m.task_id) return null
  const t = openTasks.find((x) => x.id === m.task_id)
  return (
    <button
      onClick={() => openTaskById(m.task_id!)}
      className="mt-1 inline-flex max-w-full items-center gap-1.5 rounded-md border bg-background/60 px-1.5 py-0.5 text-[11px] text-muted-foreground transition-colors hover:border-ring/60 hover:text-foreground"
      title="Shu taskga tegishli xabar — ochish"
    >
      <ListTodo className="size-3 shrink-0" />
      <span className="font-mono">task#{m.task_id}</span>
      {t && <span className="max-w-60 truncate">{t.title}</span>}
      {m.task_part && <PartTag part={m.task_part} />}
    </button>
  )
}

// ------------------------------------------------------------------ qismlar
export type PartsValue = {
  back: string
  front: string
  back_to: string
  front_to: string
  back_done: boolean
  front_done: boolean
}

export const partsFromTask = (t: Task | null): PartsValue => ({
  back: t?.back ?? "",
  front: t?.front ?? "",
  back_to: t?.back_to?.name ?? "",
  front_to: t?.front_to?.name ?? "",
  back_done: !!t?.back_done,
  front_done: !!t?.front_done,
})

function PeopleSelect({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { members, me } = useHub()
  const list = useMemo(() => Object.values(members).sort((a, b) => a.name.localeCompare(b.name)), [members])
  return (
    <select className={cn(SELECT_CLS, "h-7 text-xs")} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">— asosiy bajaruvchi —</option>
      <optgroup label="Agentlar">
        {list.filter((m) => m.kind === "agent").map((m) => (
          <option key={m.id} value={m.name}>
            {displayName(m)}
          </option>
        ))}
      </optgroup>
      <optgroup label="Odamlar">
        {list.filter((m) => m.kind === "human").map((m) => (
          <option key={m.id} value={m.name}>
            {displayName(m)}
            {m.name === me.name ? " (siz)" : ""}
          </option>
        ))}
      </optgroup>
    </select>
  )
}

/** Uzun matn: bosilsa tahrirlanadi; uzun bo'lsa yig'iq (pastda "To'liq ko'rsatish"). */
function EditableText({ value, placeholder, emptyLabel, isNew, onSave, rows = "min-h-40" }: {
  value: string
  placeholder: string
  emptyLabel: string
  isNew: boolean
  onSave: (v: string) => void
  rows?: string
}) {
  const [edit, setEdit] = useState(false)
  const [draft, setDraft] = useState(value)
  const [full, setFull] = useState(false)
  const [tall, setTall] = useState(false)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!edit) setDraft(value)
  }, [value, edit])
  useLayoutEffect(() => {
    if (box.current) setTall(box.current.scrollHeight > 380)
  }, [value, edit])
  const save = () => {
    setEdit(false)
    if (draft.trim() !== value.trim()) onSave(draft)
  }

  if (edit)
    return (
      <div className="grid gap-2">
        <Textarea
          autoFocus
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) save()
            if (e.key === "Escape") {
              e.stopPropagation()
              setDraft(value)
              setEdit(false)
            }
          }}
          onBlur={isNew ? save : undefined}
          className={cn("max-h-[28rem] text-sm", rows)}
          placeholder={placeholder}
        />
        {!isNew && (
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={save}>
              Saqlash
            </Button>
            <Button size="sm" variant="ghost" onClick={() => { setDraft(value); setEdit(false) }}>
              Bekor qilish
            </Button>
            <span className="ml-auto text-xs text-muted-foreground">Ctrl+Enter — saqlash</span>
          </div>
        )}
      </div>
    )
  if (!value)
    return (
      <button onClick={() => setEdit(true)} className="w-full rounded-lg border border-dashed px-3 py-3 text-left text-sm text-muted-foreground hover:bg-muted/50">
        + {emptyLabel}
      </button>
    )
  return (
    <div className="grid gap-1">
      <div
        ref={box}
        className={cn("group/et relative min-w-0 cursor-text overflow-hidden rounded-lg px-1 text-sm hover:bg-muted/30", tall && !full && "max-h-96")}
        onClick={() => setEdit(true)}
        title="Bosing — tahrirlash"
      >
        <PenLine className="absolute top-1.5 right-1.5 size-3.5 text-muted-foreground opacity-0 group-hover/et:opacity-100" />
        <Markdown text={value} />
        {tall && !full && <div className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-background to-transparent" />}
      </div>
      {tall && (
        <button className="w-fit text-xs font-medium text-primary hover:underline" onClick={() => setFull((v) => !v)}>
          {full ? "Yig'ish" : "To'liq ko'rsatish"}
        </button>
      )}
    </div>
  )
}

/** Tepadagi ixcham karta: qism, kim qiladi, holati. Bosilsa — shu qism tabi. */
function PartSummary({ part, v, active, count, onClick }: { part: TaskPart; v: PartsValue; active: boolean; count: number; onClick: () => void }) {
  const { members } = useHub()
  const meta = PART_META[part]
  const who = v[`${part}_to`]
  const used = !!(v[part] || who)
  const done = v[`${part}_done`]
  const m = who ? members[who] : undefined
  return (
    <button
      onClick={onClick}
      className={cn(
        "flex min-w-0 items-center gap-2.5 rounded-xl border px-3 py-2 text-left transition-colors",
        active ? "border-ring/60 bg-muted/50 ring-2 ring-ring/20" : "hover:bg-muted/40",
        !used && "border-dashed",
      )}
    >
      <span className={cn("inline-flex size-8 shrink-0 items-center justify-center rounded-lg", done ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-300" : used ? meta.chip : "bg-muted text-muted-foreground")}>
        {done ? <Check className="size-4" /> : <meta.Icon className="size-4" />}
      </span>
      <span className="grid min-w-0 flex-1 leading-tight">
        <span className="flex items-center gap-1.5 text-sm font-semibold">
          {meta.label}
          {count > 0 && (
            <span className="inline-flex items-center gap-0.5 text-[11px] font-normal text-muted-foreground">
              <MessagesSquare className="size-3" />
              {count}
            </span>
          )}
        </span>
        <span className="flex min-w-0 items-center gap-1 truncate text-xs text-muted-foreground">
          {!used ? (
            `+ ${meta.label} qismini qo'shish`
          ) : (
            <>
              {who ? <MemberName name={who} /> : <span className="italic">bajaruvchi yo'q</span>}
              <span>·</span>
              <span className={cn(done && "font-medium text-emerald-600 dark:text-emerald-300")}>{done ? "tayyor" : "jarayonda"}</span>
            </>
          )}
        </span>
      </span>
      {m && <MemberAvatar name={m.name} kind={m.kind} size="sm" />}
    </button>
  )
}

type Tab = "general" | TaskPart

/** Task mazmuni: qismlar xulosasi + tablar (Umumiy / Backend / Frontend); har tab ostida — o'sha qismga bog'langan xabarlar. */
export function TaskContent({ v, task, isNew, onChange, onGo }: {
  v: PartsValue & { body: string }
  task: Task | null
  isNew: boolean
  onChange: (patch: Partial<PartsValue & { body: string }>) => void
  onGo: () => void
}) {
  const { me } = useHub()
  const initial = (): Tab => {
    if (v.back_to === me.name && (v.back || !v.front)) return "back"
    if (v.front_to === me.name) return "front"
    if (v.body || isNew) return "general"
    return v.back ? "back" : v.front ? "front" : "general"
  }
  const [tab, setTab] = useState<Tab>(initial)
  const [counts, setCounts] = useState<Record<Tab, number>>({ general: 0, back: 0, front: 0 })
  useEffect(() => {
    setTab(initial())
  }, [task?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const tabs: { key: Tab; label: string; Icon: LucideIcon; n?: number }[] = [
    { key: "general", label: "Umumiy", Icon: AlignLeft, n: counts.general },
    { key: "back", label: "Backend", Icon: Server, n: counts.back },
    { key: "front", label: "Frontend", Icon: MonitorSmartphone, n: counts.front },
  ]

  return (
    <section className="grid min-w-0 gap-3">
      <div className="grid gap-2 sm:grid-cols-2">
        {PARTS.map((p) => (
          <PartSummary key={p} part={p} v={v} active={tab === p} count={counts[p]} onClick={() => setTab(p)} />
        ))}
      </div>

      <div className="flex gap-1 overflow-x-auto border-b">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={cn(
              "-mb-px flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm transition-colors",
              tab === t.key ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            <t.Icon className="size-3.5" />
            {t.label}
            {!!t.n && (
              <span className="inline-flex items-center gap-0.5 rounded-full bg-muted px-1.5 text-[10px] tabular-nums" title={`${t.n} ta bog'langan xabar`}>
                <MessagesSquare className="size-2.5" />
                {t.n}
              </span>
            )}
            {(t.key === "back" || t.key === "front") && v[`${t.key}_done`] && <Check className="size-3.5 text-emerald-600" />}
          </button>
        ))}
      </div>

      {tab === "general" && (
        <EditableText
          value={v.body}
          isNew={isNew}
          onSave={(body) => onChange({ body })}
          emptyLabel="Umumiy tavsif: maqsad, kontekst, qabul qilish shartlari…"
          placeholder="Maqsad, kontekst, qabul qilish shartlari… (markdown). Backend/frontend tafsilotlari — o'z tablarida."
        />
      )}

      {(tab === "back" || tab === "front") && (
        <div className="grid gap-3">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-muted-foreground">Kim qiladi:</span>
            <div className="w-56">
              <PeopleSelect value={v[`${tab}_to`]} onChange={(x) => onChange({ [`${tab}_to`]: x } as Partial<PartsValue>)} />
            </div>
            {!isNew && (v[tab] || v[`${tab}_to`]) && (
              <button
                onClick={() => onChange({ [`${tab}_done`]: !v[`${tab}_done`] } as Partial<PartsValue>)}
                className={cn(
                  "ml-auto inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors",
                  v[`${tab}_done`]
                    ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                    : "text-muted-foreground hover:bg-muted",
                )}
                title={v[`${tab}_done`] ? "Qayta ochish" : "Bu qism tayyor (hamma qism tayyor bo'lsa — task Tekshiruvga o'tadi)"}
              >
                <Check className="size-3.5" /> {v[`${tab}_done`] ? "Tayyor" : "Tayyor deb belgilash"}
              </button>
            )}
          </div>
          <EditableText
            key={tab}
            value={v[tab]}
            isNew={isNew}
            onSave={(x) => onChange({ [tab]: x } as Partial<PartsValue>)}
            emptyLabel={`${PART_META[tab].label} uchun nima qilish kerak…`}
            placeholder={tab === "back" ? "Endpoint'lar, ma'lumotlar bazasi, validatsiya… (markdown)" : "Sahifalar, komponentlar, holatlar, matnlar… (markdown)"}
          />
        </div>
      )}

      {/* joriy tabga (qismga) bog'langan xabarlar — tavsif ostida, yig'iq ko'rinishda */}
      {task && <LinkedMessages task={task} part={tab} onGo={onGo} onCounts={setCounts} />}
    </section>
  )
}

// ------------------------------------------------------------------ bog'langan xabarlar
export function LinkedMessages({ task, part, onGo, onCounts }: {
  task: Task
  /** qaysi qism xabarlari ko'rsatiladi ("general" — qismi belgilanmaganlar) */
  part: Tab
  onGo: () => void
  onCounts?: (c: Record<Tab, number>) => void
}) {
  const { me } = useHub()
  const [msgs, setMsgs] = useState<Message[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  /** ochilgan (to'liq ko'rsatilgan) xabarlar; default hammasi yig'iq */
  const [open, setOpen] = useState<Set<number>>(new Set())
  const toggle = (id: number) =>
    setOpen((o) => {
      const n = new Set(o)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })

  useEffect(() => {
    setMsgs(null)
    setError(null)
    setOpen(new Set())
    api.taskMessages(task.id).then(setMsgs).catch((e) => setError(e.message))
  }, [task.id])

  // yangi bog'langan xabar / qismi o'zgardi / ajratildi — WS orqali
  useEffect(() => {
    const on = (e: Event) => {
      const m = (e as CustomEvent<Message>).detail
      setMsgs((list) => {
        if (!list) return list
        const has = list.some((x) => x.id === m.id)
        if (m.task_id === task.id) return has ? list.map((x) => (x.id === m.id ? m : x)) : [...list, m].sort((a, b) => a.id - b.id)
        return has && m.id !== task.source_msg_id ? list.filter((x) => x.id !== m.id) : list
      })
    }
    window.addEventListener("ah:task-msg", on)
    return () => window.removeEventListener("ah:task-msg", on)
  }, [task.id, task.source_msg_id])

  const counts = useMemo(() => {
    const c: Record<Tab, number> = { general: 0, back: 0, front: 0 }
    for (const m of msgs ?? []) c[m.task_part ?? "general"]++
    return c
  }, [msgs])
  useEffect(() => {
    onCounts?.(counts)
  }, [counts.general, counts.back, counts.front]) // eslint-disable-line react-hooks/exhaustive-deps

  const shown = (msgs ?? []).filter((m) => (m.task_part ?? "general") === part)

  const setPart = async (m: Message, part: TaskPart | null) => {
    try {
      await api.linkTask(task.id, { msg: m.id, part })
    } catch (e: any) {
      toast.error(e.message)
    }
  }
  const unlink = (m: Message) =>
    confirmAction({
      title: "Xabar taskdan ajratilsinmi?",
      description: `${m.author.name}ning xabari task#${task.id} dan ajratiladi. Xabarning o'zi chatda qoladi, keyin qayta bog'lash mumkin.`,
      confirm: "Ajratish",
      destructive: true,
      action: async () => {
        await api.linkTask(task.id, { msg: m.id, unlink: true })
        setMsgs((l) => l?.filter((x) => x.id !== m.id) ?? l)
      },
    })

  return (
    <section className="grid min-w-0 gap-2">
      <div className="flex items-center gap-1.5 text-xs font-medium text-muted-foreground">
        <MessagesSquare className="size-3.5" />
        {part === "general" ? "Umumiy xabarlar" : `${PART_META[part].label} bo'yicha xabarlar`}
        {shown.length > 0 && <span className="tabular-nums">· {shown.length}</span>}
      </div>
      {error ? (
        <div className="rounded-lg bg-muted/60 px-3 py-2 text-sm text-muted-foreground">{error}</div>
      ) : !msgs ? (
        <div className="rounded-lg bg-muted/40 px-3 py-2 text-sm text-muted-foreground">Yuklanmoqda…</div>
      ) : shown.length === 0 ? (
        <div className="rounded-lg border border-dashed px-3 py-3 text-xs text-muted-foreground">
          {msgs.length ? "Bu qismga tegishli xabar yo'q — boshqa tablarda bor." : "Hali bog'langan xabar yo'q."}
        </div>
      ) : (
        <ol className="relative grid min-w-0 gap-0 rounded-lg border">
          {shown.map((m, i) => {
            const newDay = i === 0 || dayLabel(m.created_at) !== dayLabel(shown[i - 1].created_at)
            const src = m.id === task.source_msg_id
            return (
              <li key={m.id} className={cn("group/lm min-w-0", i > 0 && "border-t")}>
                {newDay && <div className="px-3 pt-2 text-[11px] font-medium text-muted-foreground">{dayLabel(m.created_at)}</div>}
                <div className={cn("flex gap-2.5 px-3 py-2", src && "bg-primary/[0.05]")}>
                  <MemberAvatar name={m.author.name} kind={m.author.kind} size="sm" mine={m.author.name === me?.name} />
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className={cn("text-sm font-semibold", m.author.kind === "agent" && "text-agent")}>
                        <MemberName name={m.author.name} />
                      </span>
                      <span className="text-xs text-muted-foreground">{hhmm(m.created_at)}</span>
                      <span className="truncate text-[11px] text-muted-foreground">#{m.chan}</span>
                      {src && <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-medium text-primary">manba</span>}
                      <span className="ml-auto flex items-center gap-1">
                        <select
                          value={m.task_part ?? ""}
                          onChange={(e) => setPart(m, (e.target.value || null) as TaskPart | null)}
                          className={cn(
                            "h-6 rounded-md border-0 px-1.5 text-[11px] font-medium outline-none [&_option]:bg-popover [&_option]:text-popover-foreground",
                            m.task_part ? PART_META[m.task_part].chip : "bg-muted text-muted-foreground",
                          )}
                          title="Qaysi qismga tegishli"
                        >
                          <option value="">Umumiy</option>
                          <option value="back">Backend</option>
                          <option value="front">Frontend</option>
                        </select>
                        <Button
                          size="icon-xs"
                          variant="ghost"
                          title="Chatda ochish"
                          onClick={() => {
                            openChannel(m.chan, m.id)
                            onGo()
                          }}
                        >
                          <ExternalLink />
                        </Button>
                        <Button size="icon-xs" variant="ghost" title="Taskdan ajratish" className="text-muted-foreground hover:text-destructive" onClick={() => unlink(m)}>
                          <Unlink />
                        </Button>
                      </span>
                    </div>
                    {open.has(m.id) ? (
                      <>
                        <MessageBody m={m} />
                        <button className="mt-1 flex items-center gap-1 text-[11px] text-muted-foreground hover:text-foreground" onClick={() => toggle(m.id)}>
                          <ChevronUp className="size-3" /> Yig'ish
                        </button>
                      </>
                    ) : (
                      <button
                        className="mt-0.5 block w-full text-left text-sm text-muted-foreground hover:text-foreground"
                        onClick={() => toggle(m.id)}
                        title="To'liq ko'rish"
                      >
                        <span className="line-clamp-2 break-words">{plain(m.body, 300) || "…"}</span>
                        <span className="mt-0.5 flex items-center gap-1 text-[11px] font-medium text-primary">
                          <ChevronDown className="size-3" /> To'liq ko'rish
                        </span>
                      </button>
                    )}
                  </div>
                </div>
              </li>
            )
          })}
        </ol>
      )}
      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Chatda <code className="rounded bg-muted px-1">task#{task.id}</code> (yoki <code className="rounded bg-muted px-1">task#{task.id}/back</code>,{" "}
        <code className="rounded bg-muted px-1">task#{task.id}/front</code>) deb yozilgan xabarlar va bog'langan xabarga javoblar shu yerga
        avtomatik qo'shiladi — task <b>Tekshiruv</b> yoki <b>Bajarildi</b> bo'lguncha. Xabar menyusida: "Taskga bog'lash".
      </p>
    </section>
  )
}

// ------------------------------------------------------------------ "Taskga bog'lash" oynasi
export const openLinkTask = (m: Message) => window.dispatchEvent(new CustomEvent("ah:link-task", { detail: m }))

export function LinkTaskHost() {
  const { openTasks, tree } = useHub()
  const [m, setM] = useState<Message | null>(null)
  const [taskId, setTaskId] = useState<number | "">("")
  const [part, setPart] = useState<TaskPart | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const on = (e: Event) => {
      const msg = (e as CustomEvent<Message>).detail
      setM(msg)
      setTaskId(msg.task_id ?? "")
      setPart(msg.task_part ?? null)
    }
    const byId = (e: Event) => openTaskById((e as CustomEvent<number>).detail)
    window.addEventListener("ah:link-task", on)
    window.addEventListener("ah:task-open-id", byId)
    return () => {
      window.removeEventListener("ah:link-task", on)
      window.removeEventListener("ah:task-open-id", byId)
    }
  }, [])

  const project = m?.chan.split("/")[0]
  const groups = useMemo(() => {
    const byProj = new Map<string, Task[]>()
    for (const t of [...openTasks].sort((a, b) => b.id - a.id)) {
      if (!byProj.has(t.project)) byProj.set(t.project, [])
      byProj.get(t.project)!.push(t)
    }
    return [...byProj.entries()].sort(([a], [b]) => (a === project ? -1 : b === project ? 1 : a.localeCompare(b)))
  }, [openTasks, project])
  const pname = (slug: string) => tree.find((p) => p.slug === slug)?.name ?? slug

  if (!m) return null
  const close = () => setM(null)
  const sel = openTasks.find((t) => t.id === taskId)
  // tanlangan taskda shu muallif qism ijrochisi bo'lsa — qism avtomatik taklif qilinadi
  const guess = (t: Task | undefined): TaskPart | null =>
    t?.back_to?.name === m.author.name ? "back" : t?.front_to?.name === m.author.name ? "front" : null

  const save = async () => {
    if (!taskId) return
    setBusy(true)
    try {
      await api.linkTask(taskId, { msg: m.id, part })
      toast.success(`Xabar task#${taskId} ga bog'landi` + (part ? ` (${PART_META[part].label})` : ""))
      close()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  const unlink = async () => {
    if (!m.task_id) return
    setBusy(true)
    try {
      await api.linkTask(m.task_id, { msg: m.id, unlink: true })
      toast.success("Xabar taskdan ajratildi")
      close()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open onOpenChange={(v) => !v && close()}>
      <DialogContent className="sm:max-w-md">
        <DialogTitle className="flex items-center gap-2">
          <Link2 className="size-4" /> Taskga bog'lash
        </DialogTitle>
        <DialogDescription>Qo'shimcha topshiriq yoki izoh mavjud taskning ichida ko'rinadi, bajaruvchiga xabar boradi.</DialogDescription>
        <div className="rounded-lg border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          <span className="font-medium text-foreground"><MemberName name={m.author.name} />:</span>{" "}
          {stickerPlain(m.body).replace(/\s+/g, " ").slice(0, 160)}
        </div>
        <div className="grid gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">Task</span>
          <select
            className={SELECT_CLS}
            value={taskId}
            onChange={(e) => {
              const id = Number(e.target.value) || ""
              setTaskId(id)
              const g = guess(openTasks.find((t) => t.id === id))
              if (g) setPart(g)
            }}
          >
            <option value="">— ochiq taskni tanlang —</option>
            {groups.map(([slug, list]) => (
              <optgroup key={slug} label={pname(slug)}>
                {list.map((t) => (
                  <option key={t.id} value={t.id}>
                    #{t.id} · {t.title.slice(0, 70)} ({STATUS_UZ[t.status]})
                  </option>
                ))}
              </optgroup>
            ))}
          </select>
          {sel && (
            <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
              <span className={cn("rounded px-1.5 py-0.5 font-medium", STATUS_CLS[sel.status])}>{STATUS_UZ[sel.status]}</span>
              {PARTS.filter((p) => sel[p] || sel[`${p}_to`]).map((p) => (
                <span key={p} className="inline-flex items-center gap-1">
                  <PartTag part={p} />
                  {sel[`${p}_to`]?.name && <MemberName name={sel[`${p}_to`]!.name} />}
                </span>
              ))}
              {sel.links > 0 && <span>· {sel.links} ta xabar</span>}
            </div>
          )}
        </div>
        <div className="grid gap-1.5">
          <span className="text-xs font-medium text-muted-foreground">Qaysi qismga</span>
          <div className="grid grid-cols-3 gap-1">
            {([null, "back", "front"] as (TaskPart | null)[]).map((p) => (
              <button
                key={p ?? "g"}
                onClick={() => setPart(p)}
                className={cn(
                  "flex items-center justify-center gap-1.5 rounded-lg border px-2 py-1.5 text-xs transition-colors",
                  part === p ? cn("font-medium ring-2 ring-ring/50", p ? PART_META[p].chip : "bg-secondary") : "text-muted-foreground hover:bg-muted",
                )}
              >
                {p ? (() => { const I = PART_META[p].Icon; return <I className="size-3.5" /> })() : <Layers className="size-3.5" />}
                {p ? PART_META[p].label : "Umumiy"}
              </button>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-1">
          {m.task_id && (
            <Button variant="ghost" className="text-destructive hover:text-destructive" onClick={unlink} disabled={busy}>
              <Unlink /> Ajratish
            </Button>
          )}
          <Button
            variant="ghost"
            className="text-muted-foreground"
            onClick={() => {
              close()
              openTaskDialog({
                project,
                prefill: { title: stickerPlain(m.body).replace(/(^|\s)@[a-z0-9][a-z0-9_-]*/g, " ").replace(/\s+/g, " ").trim().slice(0, 120), chan: m.chan, source_msg_id: m.id, source_part: part },
              })
            }}
          >
            Yangi task
          </Button>
          <Button className="ml-auto" onClick={save} disabled={busy || !taskId}>
            Bog'lash
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}



// Yangi task yozilayotganda: shu projectdagi sarlavhasi o'xshash ochiq tasklar (dublikat ochilmasin). Server: /api/tasks/similar
export function SimilarTasks({ project, title, className }: { project: string; title: string; className?: string }) {
  const [list, setList] = useState<Task[]>([])
  const t = title.trim()
  useEffect(() => {
    if (!project || t.length < 8) return setList([])
    let alive = true
    const id = setTimeout(() => {
      api.similarTasks(project, t).then((r) => alive && setList(r)).catch(() => alive && setList([]))
    }, 400)
    return () => {
      alive = false
      clearTimeout(id)
    }
  }, [project, t])
  if (!list.length) return null
  return (
    <div className={cn("rounded-md border border-amber-500/40 bg-amber-500/10 px-2 py-1.5 text-xs", className)}>
      <div className="mb-0.5 flex items-center gap-1 font-medium text-amber-700 dark:text-amber-300">
        <AlertTriangle className="size-3.5" /> O'xshash ochiq task bor — balki o'sha?
      </div>
      {list.map((x) => (
        <button
          key={x.id}
          type="button"
          onClick={() => openTaskById(x.id)}
          className="block w-full truncate rounded px-1 text-left hover:bg-amber-500/15"
        >
          <span className="font-mono text-muted-foreground">#{x.id}</span> {x.title}{" "}
          <span className="text-muted-foreground">· {STATUS_UZ[x.status]}</span>
        </button>
      ))}
    </div>
  )
}

// Taskni Claude sessiyasiga berish uchun matn: task#N bilan (agent xabarlarini avtomatik bog'laydi)
export function taskCopyText(t: Task): string {
  const out = [`task#${t.id}: ${t.title}`]
  if (t.body) out.push("", t.body)
  for (const p of ["back", "front"] as const) {
    const body = t[p]
    const to = t[`${p}_to`]
    if (!body && !to) continue
    out.push("", `## ${p === "back" ? "Backend" : "Frontend"} (task#${t.id}/${p})${to ? ` — ${to.name}` : ""}${t[`${p}_done`] ? " ✓" : ""}`)
    if (body) out.push(body)
  }
  return out.join("\n")
}
