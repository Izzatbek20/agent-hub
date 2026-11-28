// Tasklar doskasi (Trello uslubida): bitta project yoki BARCHA projectlar.
// Ustunlar: holat / kim qiladi / project bo'yicha. Kartani sudrab boshqa ustunga yoki ustun ichida boshqa joyga qo'yish mumkin.
// Ustun ostida "+ Task qo'shish" — tez yozish (Enter). Kartani bossangiz — to'liq oyna (TaskDialog).
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { api, type Task, type TaskStatus } from "@/lib/api"
import { STATUS_UZ } from "@/lib/events"
import { ago } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { NotificationBell } from "./NotificationCenter"
import { PanelToggle } from "./Panels"
import { AlignLeft, CalendarClock, FolderKanban, Hash, Kanban, LayoutList, List, ListTodo, Menu, PenLine, Plus, Search, X } from "lucide-react"
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { displayName, MemberAvatar, MemberName } from "./member"
import { lastProject, openTaskDialog, PRIORITY_COLOR, PRIORITY_UZ, saveLastProject, SELECT_CLS, STATUS_CLS, STATUSES } from "./TaskDialog"

type Filter = "all" | "mine" | "created" | "none"
type Group = "status" | "assignee" | "project"

/** Ustun ichida: avval muhimlar (high → normal → low), bir xil prioritetda — position (yangisi pastda). */
const PRIORITY_RANK: Record<string, number> = { high: 0, normal: 1, low: 2 }
const byPriority = (a: Task, b: Task) =>
  (PRIORITY_RANK[a.priority] ?? 1) - (PRIORITY_RANK[b.priority] ?? 1) || a.position - b.position

const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "Hammasi" },
  { key: "mine", label: "Menga" },
  { key: "created", label: "Men yozganlar" },
  { key: "none", label: "Biriktirilmagan" },
]
const OPEN_ST = ["todo", "doing", "review"]
const today = () => new Date().toISOString().slice(0, 10)
const overdue = (t: Task) => !!t.due && t.due < today() && OPEN_ST.includes(t.status)

function readTaskParam(): number | null {
  const m = location.hash.match(/[?&]t=(\d+)/)
  return m ? Number(m[1]) : null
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
        {t.chan && (
          <span className="inline-flex items-center">
            <Hash className="size-3" />
            {t.chan.split("/")[1]}
          </span>
        )}
        <span className="ml-auto font-mono">#{t.id}</span>
      </div>
      <div className="flex items-center gap-2 border-t pt-2 text-xs">
        <span className="min-w-0 truncate text-muted-foreground" title="Kim yozdi">
          ✍ {t.created_by ? <MemberName name={t.created_by.name} /> : "?"}
        </span>
        <span className="ml-auto inline-flex min-w-0 items-center gap-1" title="Kim qiladi">
          {t.assignee ? (
            <>
              <span className="truncate font-medium"><MemberName name={t.assignee.name} /></span>
              <MemberAvatar name={t.assignee.name} kind={t.assignee.kind} size="sm" />
            </>
          ) : (
            <span className="text-muted-foreground italic">hech kim</span>
          )}
        </span>
      </div>
    </div>
  )
}

/** Ustun ostidagi tez yozish (Trello'dagi "Add a card"). */
function QuickAdd({ needProject, onAdd, onClose }: { needProject: boolean; onAdd: (title: string, project: string) => Promise<void>; onClose: () => void }) {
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
  const [drag, setDrag] = useState<number | null>(null)
  const [drop, setDrop] = useState<{ col: string; before: number | null } | null>(null)
  const [adding, setAdding] = useState<string | null>(null)
  const p = tree.find((x) => x.slug === project)
  const projectNames = useMemo(() => Object.fromEntries(tree.map((x) => [x.slug, x.name])), [tree])
  const groupBy: Group = group === "project" && !global ? "status" : group

  const load = useCallback(() => {
    api
      .tasks({ project: project ?? undefined, status: "all" })
      .then(setTasks)
      .catch((e) => toast.error(e.message))
  }, [project])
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

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (tasks ?? [])
      .filter((t) => {
        if (filter === "mine" && t.assignee?.name !== me.name) return false
        if (filter === "created" && t.created_by?.name !== me.name) return false
        if (filter === "none" && t.assignee) return false
        if (who && t.assignee?.name !== who) return false
        if (proj && t.project !== proj) return false
        if (!showCancelled && t.status === "cancelled" && groupBy !== "status") return false
        if (needle && !`${t.title} ${t.body ?? ""} #${t.id} ${t.project}`.toLowerCase().includes(needle)) return false
        return true
      })
      .sort(byPriority)
  }, [tasks, filter, who, proj, q, me.name, showCancelled, groupBy])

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
      ...(patch.status ? { status: patch.status } : {}),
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

  const assignees = useMemo(() => [...new Set((tasks ?? []).map((t) => t.assignee?.name).filter(Boolean) as string[])].sort(), [tasks])
  const mineOpen = (tasks ?? []).filter((t) => t.assignee?.name === me.name && OPEN_ST.includes(t.status)).length
  const save = (k: string, v: string) => lsSet(k, v)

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
        {global && (
          <select className={cn(SELECT_CLS, "h-7 w-auto max-w-40 text-xs")} value={proj} onChange={(e) => setProj(e.target.value)} aria-label="Project">
            <option value="">Project: hammasi</option>
            {tree
              .filter((x) => x.slug !== "dm")
              .map((x) => (
                <option key={x.id} value={x.slug}>
                  {x.name}
                </option>
              ))}
          </select>
        )}
        <select className={cn(SELECT_CLS, "h-7 w-auto max-w-40 text-xs")} value={who} onChange={(e) => setWho(e.target.value)} aria-label="Kim qiladi">
          <option value="">Kim qiladi: hamma</option>
          {assignees.map((n) => (
            <option key={n} value={n}>
              {displayName(members[n], n)}
              {members[n]?.kind === "agent" ? " (agent)" : ""}
            </option>
          ))}
        </select>
        <div className="relative min-w-32 flex-1 sm:max-w-56">
          <Search className="absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Qidirish…" className="h-7 pl-7 text-xs" />
        </div>
        <div className="ml-auto flex flex-wrap items-center gap-1.5">
          <label className="flex items-center gap-1 text-xs text-muted-foreground">
            <input type="checkbox" checked={showCancelled} onChange={(e) => setShowCancelled(e.target.checked)} />
            bekor qilinganlar
          </label>
          {view === "board" && (
            <select
              className={cn(SELECT_CLS, "h-7 w-auto text-xs")}
              value={groupBy}
              onChange={(e) => {
                setGroup(e.target.value as Group)
                save("agenthub.tasks.group", e.target.value)
              }}
              aria-label="Ustunlar"
            >
              <option value="status">Ustunlar: holat</option>
              <option value="assignee">Ustunlar: kim qiladi</option>
              {global && <option value="project">Ustunlar: project</option>}
            </select>
          )}
          <Button size="icon-xs" variant={view === "board" ? "secondary" : "ghost"} onClick={() => (setView("board"), save("agenthub.tasks.view", "board"))} aria-label="Doska">
            <Kanban />
          </Button>
          <Button size="icon-xs" variant={view === "list" ? "secondary" : "ghost"} onClick={() => (setView("list"), save("agenthub.tasks.view", "list"))} aria-label="Ro'yxat">
            <List />
          </Button>
        </div>
      </div>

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
                <span className="text-muted-foreground">{c.tasks.length}</span>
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
                {adding === c.key ? (
                  <QuickAdd needProject={global && groupBy !== "project"} onAdd={(title, pr) => quickAdd(c, title, pr)} onClose={() => setAdding(null)} />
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
                    <td className="px-2 py-2">{t.assignee?.name ?? <span className="text-muted-foreground italic">hech kim</span>}</td>
                    <td className="px-2 py-2 text-muted-foreground">{t.created_by && <MemberName name={t.created_by.name} />}</td>
                    <td className={cn("px-2 py-2 text-xs", overdue(t) ? "font-medium text-destructive" : "text-muted-foreground")}>{t.due ?? "—"}</td>
                    <td className="px-3 py-2 text-xs text-muted-foreground">{ago(t.updated_at)}</td>
                  </tr>
                ))}
            </tbody>
          </table>
          {shown.length === 0 && <p className="p-6 text-center text-sm text-muted-foreground">Filtrga mos task yo'q</p>}
        </div>
      )}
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
