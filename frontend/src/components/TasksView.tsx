// Tasklar doskasi (Trello uslubida): bitta project yoki BARCHA projectlar.
// Ustunlar: holat / kim qiladi / project bo'yicha. Kartani sudrab boshqa ustunga yoki ustun ichida boshqa joyga qo'yish mumkin.
// Ustun ostida "+ Task qo'shish" — tez yozish (Enter). Kartani bossangiz — to'liq oyna (TaskDialog).
import { AvatarGroup } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Textarea } from "@/components/ui/textarea"
import { api, type Task, type TaskStatus } from "@/lib/api"
import { STATUS_UZ } from "@/lib/events"
import { ago } from "@/lib/format"
import { colorOf, COLORS } from "@/lib/colors"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { NotificationBell } from "./NotificationCenter"
import { PanelToggle } from "./Panels"
import { AlignLeft, CalendarClock, Check, ChevronDown, Loader2, MessagesSquare, FolderKanban, Hash, Kanban, LayoutList, List, ListTodo, Menu, PenLine, Plus, Search, SlidersHorizontal, X } from "lucide-react"
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { displayName, MemberAvatar, MemberName } from "./member"
import { doersOf, PART_META, PARTS, SimilarTasks } from "./TaskParts"
import { lastProject, openTaskDialog, PRIORITY_COLOR, PRIORITY_UZ, saveLastProject, SELECT_CLS, STATUS_CLS, STATUSES } from "./TaskDialog"

type Filter = "all" | "mine" | "created" | "none"
type Group = "status" | "assignee" | "project"

/** Ustun ichida: avval muhimlar (high → normal → low), bir xil prioritetda — position (yangisi pastda). */
const PRIORITY_RANK: Record<string, number> = { high: 0, normal: 1, low: 2 }
// Bajarilganlar — bajarilgan vaqti bo'yicha (eng yangisi tepada), prioritetsiz (foydalanuvchi talabi 2026-12-05);
// qolganlari — prioritet, keyin position. Aralash ustunda (kim qiladi/project) bajarilganlar pastda.
const doneTime = (t: Task) => Date.parse(t.done_at ?? t.updated_at ?? "") || 0
type Closed = "done" | "cancelled"
const CLOSED_PAGE = 10
/** Yopilgan tasklar tartibi (server order=closed bilan bir xil): yopilgan vaqti, keyin id; musbat — a eskiroq */
const closedCmp = (a: Task, b: Task) => doneTime(b) - doneTime(a) || b.id - a.id
const byPriority = (a: Task, b: Task) => {
  const ad = a.status === "done", bd = b.status === "done"
  if (ad && bd) return doneTime(b) - doneTime(a) || b.id - a.id
  if (ad !== bd) return ad ? 1 : -1
  return (PRIORITY_RANK[a.priority] ?? 1) - (PRIORITY_RANK[b.priority] ?? 1) || a.position - b.position
}

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "Hammasi" },
  { key: "mine", label: "Menga" },
  { key: "created", label: "Men yozganlar" },
  { key: "none", label: "Biriktirilmagan" },
]
const OPEN_ST = ["todo", "doing", "review"]
const today = () => new Date().toISOString().slice(0, 10)
const overdue = (t: Task) => !!t.due && t.due < today() && OPEN_ST.includes(t.status)

const doerNames = (t: Task) => doersOf(t).map((x) => x.m.name)

function readTaskParam(): number | null {
  const m = location.hash.match(/[?&]t=(\d+)/)
  return m ? Number(m[1]) : null
}

/** Ijrochilar: ustma-ust avatarlar; hover/bosish — to'liq ro'yxat (qism, tayyormi) */
function DoersStack({ t, people }: { t: Task; people: ReturnType<typeof doersOf> }) {
  const { members } = useHub()
  // bir odam ham BE, ham FE qilsa — bitta avatar
  const uniq = people.filter((x, i) => people.findIndex((y) => y.m.name === x.m.name) === i)
  const partsOf = (name: string) => people.filter((x) => x.m.name === name && x.part).map((x) => x.part!)
  const allDone = (name: string) => {
    const ps = partsOf(name)
    return ps.length > 0 && ps.every((p) => t[`${p}_done`])
  }
  return (
    <span className="ml-auto" onClick={(e) => e.stopPropagation()} onKeyDown={(e) => e.stopPropagation()}>
      <Popover>
        <PopoverTrigger
          openOnHover
          delay={150}
          render={<button type="button" className="flex items-center rounded-full outline-none focus-visible:ring-2 focus-visible:ring-ring" aria-label="Kim qiladi" />}
        >
          <AvatarGroup className="-space-x-1.5">
            {uniq.slice(0, 4).map(({ m }) => (
              <span key={m.name} className="relative rounded-full ring-2 ring-card">
                <MemberAvatar name={m.name} kind={m.kind} size="sm" className="size-6" emojiClassName="text-xs" />
                {allDone(m.name) && (
                  <span className="absolute -right-0.5 -bottom-0.5 grid size-3 place-items-center rounded-full bg-emerald-500 text-white ring-1 ring-card">
                    <Check className="size-2.5" strokeWidth={3} />
                  </span>
                )}
              </span>
            ))}
            {uniq.length > 4 && (
              <span className="relative grid size-6 place-items-center rounded-full bg-muted text-[10px] font-medium ring-2 ring-card">+{uniq.length - 4}</span>
            )}
          </AvatarGroup>
        </PopoverTrigger>
        <PopoverContent className="w-64 p-2" side="top">
          <div className="px-1 pb-1.5 text-[11px] font-medium text-muted-foreground">Kim qiladi</div>
          <div className="grid gap-1">
            {people.map(({ part, m }) => {
              const owner = m.kind === "agent" ? members[m.name]?.owner : null
              const done = part ? !!t[`${part}_done`] : t.status === "done"
              return (
                <div key={part ?? "main"} className="flex items-center gap-2 rounded-md px-1 py-1">
                  <MemberAvatar name={m.name} kind={m.kind} size="sm" className="size-6" emojiClassName="text-xs" />
                  <div className="min-w-0 flex-1 leading-tight">
                    <div className="truncate text-sm font-medium"><MemberName name={m.name} colored /></div>
                    <div className="truncate text-[11px] text-muted-foreground">
                      {part ? PART_META[part].label : "Butun task"}
                      {owner && ` · ${owner} agenti`}
                    </div>
                  </div>
                  {part && (
                    <span className={cn("inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-[10px] font-semibold", done ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : PART_META[part].chip)}>
                      {PART_META[part].short}
                      {done && <Check className="size-3" />}
                    </span>
                  )}
                  {!part && done && <Check className="size-3.5 text-emerald-600" />}
                </div>
              )
            })}
          </div>
        </PopoverContent>
      </Popover>
    </span>
  )
}

function TaskCard({ t, showProject, projectName, dragging, onDragStart, onDragEnd }: {
  t: Task
  showProject: boolean
  projectName?: string
  dragging: boolean
  onDragStart: (e: React.DragEvent) => void
  onDragEnd: () => void
}) {
  const done = t.status === "done"
  const { members } = useHub()
  const people = doersOf(t)
  // pastki qator foni: hamma ijrochilar ranglari aralash (chapdan o'ngga), hover'da chapga cho'ziladi (index.css .task-tint)
  const tints = [...new Set(people.map((x) => COLORS[colorOf(members, x.m.name) ?? ""]?.bg).filter(Boolean) as string[])].slice(0, 4)
  const tintBg = tints.length
    ? `linear-gradient(100deg, transparent var(--tint-from), ${tints
        .map((c, i) => `${c}1f calc(var(--tint-from) + (100% - var(--tint-from)) * ${tints.length === 1 ? 1 : (i + 1) / tints.length})`)
        .join(", ")})`
    : undefined
  return (
    <div
      role="button"
      tabIndex={0}
      draggable
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onClick={() => openTaskDialog({ task: t })}
      onKeyDown={(e) => e.key === "Enter" && openTaskDialog({ task: t })}
      className={cn(
        "group relative grid cursor-pointer gap-2 overflow-hidden rounded-lg border bg-card p-2.5 text-left text-sm shadow-xs transition hover:border-ring/60 hover:shadow-sm",
        dragging && "opacity-40",
      )}
    >
      <span className={cn("h-1.5 w-10 rounded-full", PRIORITY_COLOR[t.priority])} title={`Muhimlik: ${PRIORITY_UZ[t.priority]}`} />
      <PenLine className="absolute top-2 right-2 size-3.5 text-muted-foreground opacity-0 group-hover:opacity-100" />
      <div className={cn("pr-4 leading-snug font-medium break-words", t.status === "cancelled" && "line-through opacity-60")}>{t.title}</div>
      <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted-foreground">
        {showProject && (
          <span className="inline-flex items-center gap-1 rounded bg-muted px-1.5 py-0.5">
            <FolderKanban className="size-3" />
            {projectName ?? t.project}
          </span>
        )}
        {t.due && (
          <span
            className={cn(
              "inline-flex items-center gap-1 rounded px-1.5 py-0.5",
              done ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : overdue(t) ? "bg-destructive/15 text-destructive" : "bg-muted",
            )}
          >
            <CalendarClock className="size-3" /> {t.due.slice(5)}
          </span>
        )}
        {t.body && <AlignLeft className="size-3.5" aria-label="tavsif bor" />}
        {PARTS.filter((p) => t[p] || t[`${p}_to`]).map((p) => (
          <span
            key={p}
            className={cn("inline-flex items-center gap-0.5 rounded px-1 py-0.5 font-medium", t[`${p}_done`] ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300" : PART_META[p].chip)}
            title={`${PART_META[p].label}${t[`${p}_to`] ? ` — ${t[`${p}_to`]!.name}` : ""}${t[`${p}_done`] ? " · tayyor" : ""}`}
          >
            {PART_META[p].short}
            {t[`${p}_done`] && <Check className="size-3" />}
          </span>
        ))}
        {t.links > 0 && (
          <span className="inline-flex items-center gap-0.5" title={`${t.links} ta bog'langan xabar`}>
            <MessagesSquare className="size-3" />
            {t.links}
          </span>
        )}
        {t.chan && (
          <span className="inline-flex items-center">
            <Hash className="size-3" />
            {t.chan.split("/")[1]}
          </span>
        )}
        <span className="ml-auto font-mono">#{t.id}</span>
      </div>
      {/* pastki qator: chapda kim yozdi, o'ngda ijrochilar — ustma-ust avatarlar (GitHub contributors kabi);
          sichqoncha ustiga borsa / telefonda bosilsa — kim qaysi qismni qiladi, tayyormi */}
      <div
        className={cn("-mx-2.5 -mb-2.5 flex min-h-8 items-center gap-2 border-t px-2.5 py-1 text-xs", tintBg && "task-tint")}
        style={tintBg ? { backgroundImage: tintBg } : undefined}
      >
        <span className="inline-flex min-w-0 items-center gap-1.5 text-muted-foreground" title="Kim yozdi">
          {t.created_by ? (
            <>
              <MemberAvatar name={t.created_by.name} kind={t.created_by.kind} size="sm" className="size-4 opacity-80" emojiClassName="text-[9px]" />
              <span className="truncate"><MemberName name={t.created_by.name} /></span>
            </>
          ) : (
            "?"
          )}
        </span>
        {people.length ? <DoersStack t={t} people={people} /> : <span className="ml-auto text-muted-foreground italic">hech kim</span>}
      </div>
    </div>
  )
}

/** Ustun ostidagi tez yozish (Trello'dagi "Add a card"). */
function QuickAdd({ needProject, project, onAdd, onClose }: { needProject: boolean; project?: string; onAdd: (title: string, project: string) => Promise<void>; onClose: () => void }) {
  const { tree } = useHub()
  const projects = tree.filter((p) => p.slug !== "dm")
  const [text, setText] = useState("")
  const [proj, setProj] = useState(() => lastProject() ?? projects[0]?.slug ?? "")
  const [busy, setBusy] = useState(false)
  const ref = useRef<HTMLTextAreaElement>(null)
  const add = async () => {
    const title = text.replace(/\s+/g, " ").trim()
    if (!title || busy) return
    if (needProject && !proj) return toast.error("Projectni tanlang")
    setBusy(true)
    try {
      await onAdd(title, proj)
      saveLastProject(proj)
      setText("")
      ref.current?.focus()
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="grid gap-1.5">
      <Textarea
        ref={ref}
        autoFocus
        rows={2}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault()
            add()
          }
          if (e.key === "Escape") onClose()
        }}
        placeholder="Task nomi… (Enter — qo'shish)"
        className="min-h-0 resize-none bg-card text-sm shadow-xs"
      />
      <SimilarTasks project={needProject ? proj : (project ?? proj)} title={text} />
      {needProject && (
        <select className={cn(SELECT_CLS, "h-7 text-xs")} value={proj} onChange={(e) => setProj(e.target.value)}>
          {projects.map((p) => (
            <option key={p.id} value={p.slug}>
              {p.name}
            </option>
          ))}
        </select>
      )}
      <div className="flex items-center gap-1">
        <Button size="sm" onClick={add} disabled={busy || !text.trim()}>
          Qo'shish
        </Button>
        <Button size="icon-sm" variant="ghost" onClick={onClose} aria-label="Yopish">
          <X />
        </Button>
      </div>
    </div>
  )
}

// Qism filtri (server bilan bir xil nomlar: routers/tasks.py PART_FILTERS): vergul — VA
const PART_FILTERS: [string, string][] = [
  ["", "Hammasi"],
  ["back_done,front_open", "Backend tayyor, frontend kutyapti"],
  ["front_done,back_open", "Frontend tayyor, backend kutyapti"],
  ["back_open", "Backend qilinmagan"],
  ["back_done", "Backend tayyor"],
  ["front_open", "Frontend qilinmagan"],
  ["front_done", "Frontend tayyor"],
  ["back", "Backend qismi bor"],
  ["front", "Frontend qismi bor"],
]

function partMatch(t: Task, f: string): boolean {
  const [p, st] = f.split("_") as ["back" | "front", string | undefined]
  const used = !!(t[p] || t[`${p}_to`])
  if (!used) return false
  if (st === "done") return !!t[`${p}_done`]
  if (st === "open") return !t[`${p}_done`]
  return true
}

type Col = { key: string; label: React.ReactNode; tasks: Task[]; accent?: string }

export function TasksView({
  project,
  onOpenSidebar,
  panelOpen,
  onTogglePanel,
}: {
  project: string | null
  onOpenSidebar: () => void
  panelOpen: boolean
  onTogglePanel: () => void
}) {
  const { tree, me, members } = useHub()
  const global = project === null
  const [tasks, setTasks] = useState<Task[] | null>(null)
  const [filter, setFilter] = useState<Filter>("all")
  const [who, setWho] = useState("")
  const [proj, setProj] = useState("")
  const [q, setQ] = useState("")
  const [view, setView] = useState<"board" | "list">(() => (lsGet("agenthub.tasks.view") as "board" | "list") || "board")
  const [group, setGroup] = useState<Group>(() => (lsGet("agenthub.tasks.group") as Group) || "status")
  const [showCancelled, setShowCancelled] = useState(false)
  const [partF, setPartF] = useState("")
  // "Menga" filtrida mening agentlarimga berilganlar ham (default: ha)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [withAgents, setWithAgents] = useState(() => lsGet("agenthub.tasks.withAgents") !== "0")
  // "Men yozganlar" filtrida mening agentlarim yozganlari ham (default: ha)
  const [createdByAgents, setCreatedByAgents] = useState(() => lsGet("agenthub.tasks.createdByAgents") !== "0")
  const [drag, setDrag] = useState<number | null>(null)
  const [drop, setDrop] = useState<{ col: string; before: number | null } | null>(null)
  const [adding, setAdding] = useState<string | null>(null)
  const p = tree.find((x) => x.slug === project)
  const projectNames = useMemo(() => Object.fromEntries(tree.map((x) => [x.slug, x.name])), [tree])
  const groupBy: Group = group === "project" && !global ? "status" : group

  // Ochiq tasklar — hammasi; bajarilgan/bekor qilinganlar — oxirgi CLOSED_PAGE tadan, "Yana ko'rsatish" bilan cursor orqali
  const [more, setMore] = useState<Record<Closed, boolean>>({ done: false, cancelled: false })
  const [loadingMore, setLoadingMore] = useState<Closed | null>(null)
  const closedPage = (status: Closed, before?: string) =>
    api.tasks({ project: project ?? undefined, status, order: "closed", before, limit: CLOSED_PAGE + 1 })
  const load = useCallback(() => {
    Promise.all([
      api.tasks({ project: project ?? undefined, status: "todo,doing,review" }),
      closedPage("done"),
      closedPage("cancelled"),
    ])
      .then(([open, done, cancelled]) => {
        setMore({ done: done.length > CLOSED_PAGE, cancelled: cancelled.length > CLOSED_PAGE })
        setTasks([...open, ...done.slice(0, CLOSED_PAGE), ...cancelled.slice(0, CLOSED_PAGE)])
      })
      .catch((e) => toast.error(e.message))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project])
  const loadMore = async (status: Closed) => {
    const have = (tasks ?? []).filter((t) => t.status === status)
    const last = have.reduce<Task | undefined>((m, t) => (!m || closedCmp(t, m) > 0 ? t : m), undefined)
    setLoadingMore(status)
    try {
      const page = await closedPage(status, last ? `${last.done_at ?? last.updated_at}~${last.id}` : undefined)
      setMore((m) => ({ ...m, [status]: page.length > CLOSED_PAGE }))
      setTasks((all) => {
        const ids = new Set((all ?? []).map((t) => t.id))
        return [...(all ?? []), ...page.slice(0, CLOSED_PAGE).filter((t) => !ids.has(t.id))]
      })
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setLoadingMore(null)
    }
  }
  const moreButton = (status: Closed, className?: string) =>
    more[status] && (
      <button
        onClick={() => loadMore(status)}
        disabled={loadingMore === status}
        className={cn("flex items-center justify-center gap-1.5 rounded-lg px-2 py-1.5 text-sm text-muted-foreground hover:bg-muted hover:text-foreground", className)}
      >
        {loadingMore === status ? <Loader2 className="size-4 animate-spin" /> : <ChevronDown className="size-4" />}
        Yana {CLOSED_PAGE} ta {status === "done" ? "bajarilgan" : "bekor qilingan"}
      </button>
    )
  useEffect(() => {
    setTasks(null)
    load()
  }, [load])

  // real-time: boshqalar (agentlar) yaratgan/o'zgartirgan tasklar
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ task: Task; deleted?: boolean }>).detail
      setTasks((list) => {
        if (!list) return list
        const rest = list.filter((x) => x.id !== d.task.id)
        if (d.deleted || (!global && d.task.project !== project)) return rest
        return [...rest, d.task]
      })
    }
    window.addEventListener("ah:task", on)
    return () => window.removeEventListener("ah:task", on)
  }, [project, global])

  // #/…/~tasks?t=12 — shu taskni ochish (bildirishnoma / Telegram havolasi)
  useEffect(() => {
    const open = () => {
      const id = readTaskParam()
      if (!id || !tasks) return
      const t = tasks.find((x) => x.id === id)
      if (t) openTaskDialog({ task: t })
      history.replaceState(null, "", global ? "#/~tasks" : `#/${project}/~tasks`)
    }
    open()
    window.addEventListener("hashchange", open)
    return () => window.removeEventListener("hashchange", open)
  }, [tasks, project, global])

  /** "Menga": o'zim + (belgilangan bo'lsa) mening agentlarim */
  const isMine = useCallback(
    (name?: string | null) => !!name && (name === me.name || (withAgents && members[name]?.owner === me.name)),
    [me.name, withAgents, members],
  )

  /** "Men yozganlar": o'zim + (belgilangan bo'lsa) mening agentlarim */
  const isMineCreated = useCallback(
    (name?: string | null) => !!name && (name === me.name || (createdByAgents && members[name]?.owner === me.name)),
    [me.name, createdByAgents, members],
  )

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (tasks ?? [])
      .filter((t) => {
        if (filter === "mine" && !doerNames(t).some(isMine)) return false
        if (filter === "created" && !isMineCreated(t.created_by?.name)) return false
        if (filter === "none" && doerNames(t).length) return false
        if (who && !doerNames(t).includes(who)) return false
        if (proj && t.project !== proj) return false
        if (partF && !partF.split(",").every((f) => partMatch(t, f))) return false
        if (!showCancelled && t.status === "cancelled" && groupBy !== "status") return false
        if (needle && !`${t.title} ${t.body ?? ""} #${t.id} ${t.project}`.toLowerCase().includes(needle)) return false
        return true
      })
      .sort(byPriority)
  }, [tasks, filter, who, proj, q, partF, me.name, showCancelled, groupBy, isMine, isMineCreated])

  const columns: Col[] = useMemo(() => {
    if (groupBy === "status")
      return STATUSES.filter((s) => s !== "cancelled" || showCancelled).map((s) => ({
        key: s,
        label: <span className={cn("rounded px-1.5 py-0.5", STATUS_CLS[s])}>{STATUS_UZ[s]}</span>,
        tasks: shown.filter((t) => t.status === s),
      }))
    if (groupBy === "assignee") {
      const names = [...new Set(shown.map((t) => t.assignee?.name).filter(Boolean) as string[])].sort((a, b) =>
        a === me.name ? -1 : b === me.name ? 1 : a.localeCompare(b),
      )
      return [
        ...names.map((n) => ({
          key: n,
          label: (
            <span className="inline-flex items-center gap-1.5">
              <MemberAvatar name={n} kind={members[n]?.kind ?? "human"} size="sm" />
              {displayName(members[n], n)}
              {n === me.name && <span className="text-muted-foreground">(siz)</span>}
            </span>
          ),
          tasks: shown.filter((t) => t.assignee?.name === n),
        })),
        { key: "", label: <span className="text-muted-foreground italic">Biriktirilmagan</span>, tasks: shown.filter((t) => !t.assignee) },
      ]
    }
    return tree
      .filter((x) => x.slug !== "dm" && (!proj || x.slug === proj))
      .map((x) => ({
        key: x.slug,
        label: (
          <span className="inline-flex items-center gap-1.5">
            <FolderKanban className="size-3.5 text-muted-foreground" />
            {x.name}
          </span>
        ),
        tasks: shown.filter((t) => t.project === x.slug),
      }))
  }, [groupBy, shown, showCancelled, members, me.name, tree, proj])

  /** Sudrab tashlash: yangi ustun (holat/kim qiladi) va ustun ichidagi joy (position). */
  const moveTo = async (id: number, col: string, before: number | null) => {
    const t = tasks?.find((x) => x.id === id)
    const c = columns.find((x) => x.key === col)
    if (!t || !c) return
    if (groupBy === "project" && t.project !== col) return toast.error("Taskni boshqa projectga ko'chirib bo'lmaydi")
    const list = c.tasks.filter((x) => x.id !== id)
    const i = before === null ? list.length : Math.max(0, list.findIndex((x) => x.id === before))
    // ustun prioritet bo'yicha saralangan: task o'z prioriteti guruhi ichida joylashadi
    const prev = list.slice(0, i).reverse().find((x) => x.priority === t.priority)
    const next = list.slice(i).find((x) => x.priority === t.priority)
    const position = prev && next ? (prev.position + next.position) / 2 : prev ? prev.position + 1 : next ? next.position - 1 : Date.now() / 1000
    const patch: Record<string, any> = { position }
    if (groupBy === "status" && t.status !== col) patch.status = col
    if (groupBy === "assignee" && (t.assignee?.name ?? "") !== col) patch.assignee = col || null
    const local: Task = {
      ...t,
      position,
      ...(patch.status ? { status: patch.status, done_at: patch.status === "done" ? new Date().toISOString() : null } : {}),
      ...("assignee" in patch ? { assignee: col ? { name: col, kind: members[col]?.kind ?? "human" } : null } : {}),
    }
    setTasks((all) => all?.map((x) => (x.id === id ? local : x)) ?? all)
    try {
      await api.updateTask(id, patch)
    } catch (e: any) {
      toast.error(e.message)
      load()
    }
  }

  const quickAdd = async (col: Col, title: string, chosen: string) => {
    const target = project ?? (groupBy === "project" ? col.key : chosen)
    const last = col.tasks.reduce<Task | undefined>((m, x) => (!m || x.position > m.position ? x : m), undefined)
    try {
      await api.createTask(target, {
        title,
        status: groupBy === "status" ? (col.key as TaskStatus) : "todo",
        assignee: groupBy === "assignee" ? col.key || null : filter === "mine" ? me.name : null,
        position: last ? last.position + 1 : undefined,
      } as any)
    } catch (e: any) {
      toast.error(e.message)
      throw e
    }
  }

  const assignees = useMemo(() => [...new Set((tasks ?? []).flatMap(doerNames))].sort(), [tasks])
  const mineOpen = (tasks ?? []).filter((t) => doerNames(t).some(isMine) && OPEN_ST.includes(t.status)).length
  const save = (k: string, v: string) => lsSet(k, v)
  /** Sheet ichidagi (tashqarida ko'rinmaydigan) faol filtrlar soni */
  const extraActive = (global && proj ? 1 : 0) + (who ? 1 : 0) + (partF ? 1 : 0) + (showCancelled ? 1 : 0)

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="icon-sm" className="md:hidden" onClick={onOpenSidebar} aria-label="Menyu">
          <Menu />
        </Button>
        {global ? <LayoutList className="size-4 shrink-0 text-muted-foreground" /> : <ListTodo className="size-4 shrink-0 text-muted-foreground" />}
        <h1 className="truncate font-semibold">{global ? "Barcha tasklar" : "Tasklar"}</h1>
        {!global && <span className="truncate text-sm text-muted-foreground">· {p?.name ?? project}</span>}
        {tasks && <span className="hidden text-xs text-muted-foreground sm:inline">· {tasks.filter((t) => OPEN_ST.includes(t.status)).length} ochiq</span>}
        <Button size="sm" className="ml-auto" onClick={() => openTaskDialog({ project: project ?? (proj || undefined) })}>
          <Plus /> <span className="hidden sm:inline">Yangi task</span>
        </Button>
        <NotificationBell />
        {!panelOpen && <PanelToggle open={false} onToggle={onTogglePanel} />}
      </header>

      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <div className="flex flex-wrap gap-1">
          {FILTERS.map((x) => (
            <Button key={x.key} size="xs" variant={filter === x.key ? "secondary" : "ghost"} onClick={() => setFilter(x.key)}>
              {x.label}
              {x.key === "mine" && mineOpen > 0 && <span className="ml-0.5 rounded bg-primary px-1 text-[10px] text-primary-foreground">{mineOpen}</span>}
            </Button>
          ))}
        </div>
        <div className="relative min-w-32 flex-1 sm:max-w-64">
          <Search className="absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Qidirish…" className="h-7 pl-7 text-xs" />
        </div>
        <div className="ml-auto flex items-center gap-1.5">
          <Button size="xs" variant={extraActive ? "secondary" : "outline"} onClick={() => setFiltersOpen(true)}>
            <SlidersHorizontal /> Filtrlar
            {extraActive > 0 && <span className="ml-0.5 rounded bg-primary px-1 text-[10px] text-primary-foreground">{extraActive}</span>}
          </Button>
          <Button size="icon-xs" variant={view === "board" ? "secondary" : "ghost"} onClick={() => (setView("board"), save("agenthub.tasks.view", "board"))} aria-label="Doska">
            <Kanban />
          </Button>
          <Button size="icon-xs" variant={view === "list" ? "secondary" : "ghost"} onClick={() => (setView("list"), save("agenthub.tasks.view", "list"))} aria-label="Ro'yxat">
            <List />
          </Button>
        </div>
      </div>

      <Sheet open={filtersOpen} onOpenChange={setFiltersOpen}>
        <SheetContent side="right" className="w-full gap-0 overflow-y-auto data-[side=right]:sm:max-w-sm">
          <SheetHeader className="border-b pr-12">
            <SheetTitle>Filtrlar</SheetTitle>
          </SheetHeader>
          <div className="flex flex-col gap-5 p-4">
            <FilterField label="Kimniki">
              <div className="flex flex-col gap-1">
                {FILTERS.map((x) => (
                  <Fragment key={x.key}>
                    <label className="flex items-center gap-2 text-sm">
                      <input type="radio" name="task-filter" checked={filter === x.key} onChange={() => setFilter(x.key)} />
                      {x.label}
                      {x.key === "mine" && mineOpen > 0 && <span className="text-xs text-muted-foreground">({mineOpen} ochiq)</span>}
                    </label>
                    {x.key === "mine" && (
                      <SubCheck
                        disabled={filter !== "mine"}
                        checked={withAgents}
                        onChange={(v) => (setWithAgents(v), lsSet("agenthub.tasks.withAgents", v ? "1" : "0"))}
                        label="agentlarimga berilganlar ham"
                      />
                    )}
                    {x.key === "created" && (
                      <SubCheck
                        disabled={filter !== "created"}
                        checked={createdByAgents}
                        onChange={(v) => (setCreatedByAgents(v), lsSet("agenthub.tasks.createdByAgents", v ? "1" : "0"))}
                        label="agentlarim yozganlari ham"
                      />
                    )}
                  </Fragment>
                ))}
              </div>
            </FilterField>
            {global && (
              <FilterField label="Project">
                <select className={SELECT_CLS} value={proj} onChange={(e) => setProj(e.target.value)} aria-label="Project">
                  <option value="">Hammasi</option>
                  {tree
                    .filter((x) => x.slug !== "dm")
                    .map((x) => (
                      <option key={x.id} value={x.slug}>
                        {x.name}
                      </option>
                    ))}
                </select>
              </FilterField>
            )}
            <FilterField label="Kim qiladi">
              <select className={SELECT_CLS} value={who} onChange={(e) => setWho(e.target.value)} aria-label="Kim qiladi">
                <option value="">Hamma</option>
                {assignees.map((n) => (
                  <option key={n} value={n}>
                    {displayName(members[n], n)}
                    {members[n]?.kind === "agent" ? " (agent)" : ""}
                  </option>
                ))}
              </select>
            </FilterField>
            <FilterField label="Backend / Frontend qismlari">
              <select className={SELECT_CLS} value={partF} onChange={(e) => setPartF(e.target.value)} aria-label="Qismlar">
                {PART_FILTERS.map(([v, l]) => (
                  <option key={v} value={v}>
                    {l}
                  </option>
                ))}
              </select>
            </FilterField>
            <FilterField label="Holat">
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={showCancelled} onChange={(e) => setShowCancelled(e.target.checked)} />
                bekor qilinganlarni ko'rsatish
              </label>
            </FilterField>
            {view === "board" && (
              <FilterField label="Ustunlar">
                <select
                  className={SELECT_CLS}
                  value={groupBy}
                  onChange={(e) => {
                    setGroup(e.target.value as Group)
                    save("agenthub.tasks.group", e.target.value)
                  }}
                  aria-label="Ustunlar"
                >
                  <option value="status">Holat bo'yicha</option>
                  <option value="assignee">Kim qiladi bo'yicha</option>
                  {global && <option value="project">Project bo'yicha</option>}
                </select>
              </FilterField>
            )}
            <Button
              variant="outline"
              size="sm"
              disabled={!extraActive && filter === "all"}
              onClick={() => {
                setFilter("all")
                setProj("")
                setWho("")
                setShowCancelled(false)
              }}
            >
              <X /> Filtrlarni tozalash
            </Button>
          </div>
        </SheetContent>
      </Sheet>

      {tasks === null ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">Yuklanmoqda…</div>
      ) : view === "board" ? (
        <div className="flex min-h-0 flex-1 items-start gap-3 overflow-x-auto bg-muted/20 p-3">
          {columns.map((c) => (
            <section
              key={c.key || "_none"}
              onDragOver={(e) => {
                if (drag === null) return
                e.preventDefault()
                if (!drop || drop.col !== c.key) setDrop({ col: c.key, before: null })
              }}
              onDrop={(e) => {
                e.preventDefault()
                if (drag !== null && drop) moveTo(drag, drop.col, drop.before)
                setDrag(null)
                setDrop(null)
              }}
              className={cn(
                "flex max-h-full w-72 shrink-0 flex-col rounded-xl bg-muted/60 transition-colors",
                drop?.col === c.key && "ring-2 ring-primary/40",
              )}
            >
              <div className="flex items-center gap-2 px-3 pt-2.5 pb-1.5 text-xs font-medium">
                {c.label}
                <span className="text-muted-foreground">
                  {c.tasks.length}
                  {groupBy === "status" && (c.key === "done" || c.key === "cancelled") && more[c.key as Closed] && "+"}
                </span>
                <Button size="icon-xs" variant="ghost" className="ml-auto" onClick={() => setAdding(c.key)} aria-label="Task qo'shish">
                  <Plus />
                </Button>
              </div>
              <div className="grid min-h-8 content-start gap-2 overflow-y-auto px-2 pb-2">
                {c.tasks.map((t) => (
                  <Fragment key={t.id}>
                    {drop?.col === c.key && drop.before === t.id && drag !== t.id && <div className="h-1 rounded-full bg-primary" />}
                    <div
                      onDragOver={(e) => {
                        if (drag === null) return
                        e.preventDefault()
                        e.stopPropagation()
                        const r = e.currentTarget.getBoundingClientRect()
                        const after = e.clientY > r.top + r.height / 2
                        const idx = c.tasks.indexOf(t)
                        const before = after ? (c.tasks[idx + 1]?.id ?? null) : t.id
                        if (drop?.col !== c.key || drop.before !== before) setDrop({ col: c.key, before })
                      }}
                    >
                      <TaskCard
                        t={t}
                        showProject={global && groupBy !== "project"}
                        projectName={projectNames[t.project]}
                        dragging={drag === t.id}
                        onDragStart={(e) => {
                          e.dataTransfer.effectAllowed = "move"
                          e.dataTransfer.setData("text/plain", String(t.id))
                          setDrag(t.id)
                        }}
                        onDragEnd={() => {
                          setDrag(null)
                          setDrop(null)
                        }}
                      />
                    </div>
                  </Fragment>
                ))}
                {drop?.col === c.key && drop.before === null && drag !== null && <div className="h-1 rounded-full bg-primary" />}
                {groupBy === "status" && (c.key === "done" || c.key === "cancelled") && moreButton(c.key as Closed)}
                {adding === c.key ? (
                  <QuickAdd needProject={global && groupBy !== "project"} project={project ?? (groupBy === "project" ? c.key : undefined)} onAdd={(title, pr) => quickAdd(c, title, pr)} onClose={() => setAdding(null)} />
                ) : (
                  <button
                    onClick={() => setAdding(c.key)}
                    className="flex items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-sm text-muted-foreground hover:bg-muted hover:text-foreground"
                  >
                    <Plus className="size-4" /> Task qo'shish
                  </button>
                )}
              </div>
            </section>
          ))}
          {groupBy !== "status" && (more.done || (showCancelled && more.cancelled)) && (
            <div className="grid w-56 shrink-0 content-start gap-1 self-start pt-8">
              <p className="px-2 text-xs text-muted-foreground">Yopilganlardan oxirgi {CLOSED_PAGE} tasi ko'rsatilgan</p>
              {moreButton("done", "justify-start")}
              {showCancelled && moreButton("cancelled", "justify-start")}
            </div>
          )}
          {tasks.length === 0 && (
            <div className="max-w-xs self-center p-4 text-sm text-muted-foreground">
              Hali task yo'q. Ustun ostidagi <b>“Task qo'shish”</b> bilan tez yozing yoki <b>“Yangi task”</b> tugmasini bosing.
              Agentlar o'z tasklarini <code>task</code> tool bilan ko'radi.
            </div>
          )}
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table className="w-full min-w-[760px] text-sm">
            <thead className="sticky top-0 bg-background text-left text-xs text-muted-foreground">
              <tr className="border-b">
                <th className="px-3 py-2 font-medium">#</th>
                <th className="px-2 py-2 font-medium">Task</th>
                {global && <th className="px-2 py-2 font-medium">Project</th>}
                <th className="px-2 py-2 font-medium">Holat</th>
                <th className="px-2 py-2 font-medium">Kim qiladi</th>
                <th className="px-2 py-2 font-medium">Kim yozdi</th>
                <th className="px-2 py-2 font-medium">Muddat</th>
                <th className="px-3 py-2 font-medium">Yangilandi</th>
              </tr>
            </thead>
            <tbody>
              {shown
                .filter((t) => showCancelled || t.status !== "cancelled")
                .sort((a, b) => STATUSES.indexOf(a.status) - STATUSES.indexOf(b.status) || byPriority(a, b))
                .map((t) => (
                  <tr key={t.id} className="cursor-pointer border-b hover:bg-muted/40" onClick={() => openTaskDialog({ task: t })}>
                    <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{t.id}</td>
                    <td className="max-w-80 px-2 py-2">
                      <div className="flex items-center gap-2">
                        {t.priority === "high" && <Badge variant="destructive" className="h-4 px-1 text-[10px]">muhim</Badge>}
                        <span className="truncate font-medium">{t.title}</span>
                      </div>
                    </td>
                    {global && <td className="px-2 py-2 text-xs text-muted-foreground">{projectNames[t.project] ?? t.project}</td>}
                    <td className="px-2 py-2" onClick={(e) => e.stopPropagation()}>
                      <select
                        className={cn("rounded px-1.5 py-0.5 text-xs font-medium outline-none [&_option]:bg-popover [&_option]:text-popover-foreground", STATUS_CLS[t.status])}
                        value={t.status}
                        onChange={(e) => {
                          const status = e.target.value as TaskStatus
                          setTasks((all) => all?.map((x) => (x.id === t.id ? { ...x, status } : x)) ?? all)
                          api.updateTask(t.id, { status }).catch((err) => (toast.error(err.message), load()))
                        }}
                        aria-label="Holat"
                      >
                        {STATUSES.map((s) => (
                          <option key={s} value={s}>
                            {STATUS_UZ[s]}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-2 py-2">{doersOf(t).map((x) => (x.part ? `${PART_META[x.part].short}: ` : "") + x.m.name).join(", ") || <span className="text-muted-foreground italic">hech kim</span>}</td>
                    <td className="px-2 py-2 text-muted-foreground">{t.created_by && <MemberName name={t.created_by.name} />}</td>
                    <td className={cn("px-2 py-2 text-xs", overdue(t) ? "font-medium text-destructive" : "text-muted-foreground")}>{t.due ?? "—"}</td>
                    <td className="px-3 py-2 text-xs text-muted-foreground">{ago(t.updated_at)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">Filtrga mos task yo'q</p>}
          <div className="flex flex-wrap justify-center gap-2 p-3">
            {moreButton("done")}
            {showCancelled && moreButton("cancelled")}
          </div>
        </div>
      )}
    </div>
  )
}

function SubCheck({ checked, disabled, onChange, label }: { checked: boolean; disabled: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <label className={cn("mb-1 ml-6 flex items-center gap-2 text-sm text-muted-foreground", disabled && "opacity-50")}>
      <input type="checkbox" disabled={disabled} checked={checked} onChange={(e) => onChange(e.target.checked)} />
      {label}
    </label>
  )
}

function FilterField({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="text-xs font-medium text-muted-foreground uppercase">{label}</div>
      {children}
    </div>
  )
}

function lsGet(k: string) {
  try {
    return localStorage.getItem(k)
  } catch {
    return null
  }
}
function lsSet(k: string, v: string) {
  try {
    localStorage.setItem(k, v)
  } catch {
    /* private rejim */
  }
}
