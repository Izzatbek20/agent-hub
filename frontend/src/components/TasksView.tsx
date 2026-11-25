// Project tasklari: kanban (holat ustunlari, sudrab o'tkazish) yoki ro'yxat. Kim yozdi / kim qiladi har kartochkada.
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { api, type Task, type TaskStatus } from "@/lib/api"
import { STATUS_UZ } from "@/lib/events"
import { ago } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { CalendarClock, Hash, Kanban, List, ListTodo, Menu, Plus, Search } from "lucide-react"
import { useCallback, useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { openTaskDialog, PRIORITY_UZ, SELECT_CLS, STATUSES, Who } from "./TaskDialog"

type Filter = "all" | "mine" | "created" | "none"
const FILTERS: { key: Filter; label: string }[] = [
  { key: "all", label: "Hammasi" },
  { key: "mine", label: "Menga" },
  { key: "created", label: "Men yozganlar" },
  { key: "none", label: "Biriktirilmagan" },
]

export const STATUS_CLS: Record<TaskStatus, string> = {
  todo: "bg-muted text-muted-foreground",
  doing: "bg-primary/15 text-primary",
  review: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  done: "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300",
  cancelled: "bg-muted text-muted-foreground line-through",
}
const PRIORITY_DOT = { high: "bg-red-500", normal: "bg-muted-foreground/40", low: "bg-sky-400/60" }

const today = () => new Date().toISOString().slice(0, 10)
const overdue = (t: Task) => !!t.due && t.due < today() && !["done", "cancelled"].includes(t.status)
const PR_ORDER = { high: 0, normal: 1, low: 2 }

function readTaskParam(): number | null {
  const m = location.hash.match(/[?&]t=(\d+)/)
  return m ? Number(m[1]) : null
}

function TaskCard({ t, onDragStart }: { t: Task; onDragStart: (e: React.DragEvent) => void }) {
  return (
    <button
      draggable
      onDragStart={onDragStart}
      onClick={() => openTaskDialog({ project: t.project, task: t })}
      className="group grid w-full gap-2 rounded-lg border bg-card p-2.5 text-left text-sm shadow-xs transition-colors hover:border-ring/50 hover:bg-muted/40"
    >
      <div className="flex items-start gap-2">
        <span className={cn("mt-1.5 size-2 shrink-0 rounded-full", PRIORITY_DOT[t.priority])} title={PRIORITY_UZ[t.priority]} />
        <span className={cn("line-clamp-3 min-w-0 flex-1 font-medium break-words", t.status === "cancelled" && "line-through opacity-60")}>
          {t.title}
        </span>
        <span className="shrink-0 font-mono text-[10px] text-muted-foreground">#{t.id}</span>
      </div>
      <div className="grid gap-1 text-xs">
        <Who label="Qiladi" m={t.assignee} />
        <Who label="Yozdi" m={t.created_by} />
      </div>
      {(t.due || t.chan || t.priority === "high") && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          {t.priority === "high" && <Badge variant="destructive" className="h-4 px-1.5 text-[10px]">muhim</Badge>}
          {t.due && (
            <span className={cn("inline-flex items-center gap-1 text-muted-foreground", overdue(t) && "font-medium text-destructive")}>
              <CalendarClock className="size-3" /> {t.due}
            </span>
          )}
          {t.chan && (
            <span className="inline-flex items-center gap-0.5 text-muted-foreground">
              <Hash className="size-3" />
              {t.chan.split("/")[1]}
            </span>
          )}
        </div>
      )}
    </button>
  )
}

export function TasksView({ project, onOpenSidebar }: { project: string; onOpenSidebar: () => void }) {
  const { tree, me, members } = useHub()
  const [tasks, setTasks] = useState<Task[] | null>(null)
  const [filter, setFilter] = useState<Filter>("all")
  const [who, setWho] = useState("")
  const [q, setQ] = useState("")
  const [view, setView] = useState<"board" | "list">(() => (localStorageGet("agenthub.tasks.view") as "board" | "list") || "board")
  const [showCancelled, setShowCancelled] = useState(false)
  const [over, setOver] = useState<TaskStatus | null>(null)
  const p = tree.find((x) => x.slug === project)

  const load = useCallback(() => {
    api
      .tasks({ project, status: "all" })
      .then(setTasks)
      .catch((e) => toast.error(e.message))
  }, [project])
  useEffect(() => {
    setTasks(null)
    load()
  }, [load])

  // real-time: boshqalar yaratgan/o'zgartirgan tasklar
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ task: Task; deleted?: boolean }>).detail
      setTasks((list) => {
        if (!list) return list
        const rest = list.filter((x) => x.id !== d.task.id)
        if (d.deleted || d.task.project !== project) return rest
        return [d.task, ...rest]
      })
    }
    window.addEventListener("ah:task", on)
    return () => window.removeEventListener("ah:task", on)
  }, [project])

  // #/project/~tasks?t=12 — shu taskni ochish (bildirishnoma / Telegram havolasi)
  useEffect(() => {
    const open = () => {
      const id = readTaskParam()
      if (!id || !tasks) return
      const t = tasks.find((x) => x.id === id)
      if (t) openTaskDialog({ project, task: t })
      history.replaceState(null, "", `#/${project}/~tasks`)
    }
    open()
    window.addEventListener("hashchange", open)
    return () => window.removeEventListener("hashchange", open)
  }, [tasks, project])

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase()
    return (tasks ?? [])
      .filter((t) => {
        if (filter === "mine" && t.assignee?.name !== me.name) return false
        if (filter === "created" && t.created_by?.name !== me.name) return false
        if (filter === "none" && t.assignee) return false
        if (who && t.assignee?.name !== who) return false
        if (needle && !`${t.title} ${t.body ?? ""} #${t.id}`.toLowerCase().includes(needle)) return false
        return true
      })
      .sort((a, b) => PR_ORDER[a.priority] - PR_ORDER[b.priority] || b.id - a.id)
  }, [tasks, filter, who, q, me.name])

  const move = async (id: number, status: TaskStatus) => {
    const t = tasks?.find((x) => x.id === id)
    if (!t || t.status === status) return
    setTasks((list) => list?.map((x) => (x.id === id ? { ...x, status } : x)) ?? list)
    try {
      await api.updateTask(id, { status })
    } catch (e: any) {
      toast.error(e.message)
      load()
    }
  }

  const columns = STATUSES.filter((s) => s !== "cancelled" || showCancelled)
  const assignees = useMemo(
    () => [...new Set((tasks ?? []).map((t) => t.assignee?.name).filter(Boolean) as string[])].sort(),
    [tasks],
  )
  const mineOpen = (tasks ?? []).filter((t) => t.assignee?.name === me.name && ["todo", "doing", "review"].includes(t.status)).length
  const setViewSaved = (v: "board" | "list") => {
    setView(v)
    localStorageSet("agenthub.tasks.view", v)
  }

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="icon-sm" className="md:hidden" onClick={onOpenSidebar} aria-label="Menyu">
          <Menu />
        </Button>
        <ListTodo className="size-4 shrink-0 text-muted-foreground" />
        <h1 className="truncate font-semibold">Tasklar</h1>
        <span className="truncate text-sm text-muted-foreground">· {p?.name ?? project}</span>
        <Button size="sm" className="ml-auto" onClick={() => openTaskDialog({ project })}>
          <Plus /> <span className="hidden sm:inline">Yangi task</span>
        </Button>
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
        <select className={cn(SELECT_CLS, "h-7 w-auto max-w-40 text-xs")} value={who} onChange={(e) => setWho(e.target.value)} aria-label="Kim qiladi">
          <option value="">Kim qiladi: hamma</option>
          {assignees.map((n) => (
            <option key={n} value={n}>
              {n}
              {members[n]?.kind === "agent" ? " (agent)" : ""}
            </option>
          ))}
        </select>
        <div className="relative min-w-32 flex-1 sm:max-w-56">
          <Search className="absolute top-1/2 left-2 size-3.5 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Qidirish…" className="h-7 pl-7 text-xs" />
        </div>
        <div className="ml-auto flex items-center gap-1">
          <label className="mr-1 flex items-center gap-1 text-xs text-muted-foreground">
            <input type="checkbox" checked={showCancelled} onChange={(e) => setShowCancelled(e.target.checked)} />
            bekor qilinganlar
          </label>
          <Button size="icon-xs" variant={view === "board" ? "secondary" : "ghost"} onClick={() => setViewSaved("board")} aria-label="Kanban">
            <Kanban />
          </Button>
          <Button size="icon-xs" variant={view === "list" ? "secondary" : "ghost"} onClick={() => setViewSaved("list")} aria-label="Ro'yxat">
            <List />
          </Button>
        </div>
      </div>

      {tasks === null ? (
        <div className="flex flex-1 items-center justify-center text-sm text-muted-foreground">Yuklanmoqda…</div>
      ) : tasks.length === 0 ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-muted-foreground">
          <ListTodo className="size-8 opacity-40" />
          <p className="font-medium text-foreground">Bu projectda hali task yo'q</p>
          <p className="max-w-sm text-sm">
            Task yozing va kim qilishini tanlang (odam yoki agent). Agentlar o'z tasklarini <code>task</code> tool bilan ko'radi va holatini o'zgartiradi.
          </p>
          <Button onClick={() => openTaskDialog({ project })}>
            <Plus /> Birinchi task
          </Button>
        </div>
      ) : view === "board" ? (
        <div className="flex min-h-0 flex-1 gap-3 overflow-x-auto p-3">
          {columns.map((s) => {
            const col = shown.filter((t) => t.status === s)
            return (
              <section
                key={s}
                onDragOver={(e) => {
                  e.preventDefault()
                  setOver(s)
                }}
                onDragLeave={() => setOver((o) => (o === s ? null : o))}
                onDrop={(e) => {
                  e.preventDefault()
                  setOver(null)
                  move(Number(e.dataTransfer.getData("text/task")), s)
                }}
                className={cn(
                  "flex w-72 shrink-0 flex-col rounded-xl bg-muted/40 transition-colors",
                  over === s && "bg-primary/10 ring-2 ring-primary/40",
                )}
              >
                <div className="flex items-center gap-2 px-3 pt-2.5 pb-1.5">
                  <span className={cn("rounded px-1.5 py-0.5 text-xs font-medium", STATUS_CLS[s])}>{STATUS_UZ[s]}</span>
                  <span className="text-xs text-muted-foreground">{col.length}</span>
                  {s === "todo" && (
                    <Button size="icon-xs" variant="ghost" className="ml-auto" onClick={() => openTaskDialog({ project })} aria-label="Yangi task">
                      <Plus />
                    </Button>
                  )}
                </div>
                <div className="grid min-h-0 flex-1 content-start gap-2 overflow-y-auto px-2 pb-2">
                  {col.map((t) => (
                    <TaskCard key={t.id} t={t} onDragStart={(e) => e.dataTransfer.setData("text/task", String(t.id))} />
                  ))}
                  {col.length === 0 && <p className="px-1 py-4 text-center text-xs text-muted-foreground">bo'sh</p>}
                </div>
              </section>
            )
          })}
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead className="sticky top-0 bg-background text-left text-xs text-muted-foreground">
              <tr className="border-b">
                <th className="px-3 py-2 font-medium">#</th>
                <th className="px-2 py-2 font-medium">Task</th>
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
                .map((t) => (
                  <tr key={t.id} className="cursor-pointer border-b hover:bg-muted/40" onClick={() => openTaskDialog({ project, task: t })}>
                    <td className="px-3 py-2 font-mono text-xs text-muted-foreground">{t.id}</td>
                    <td className="max-w-80 px-2 py-2">
                      <div className="flex items-center gap-2">
                        <span className={cn("size-2 shrink-0 rounded-full", PRIORITY_DOT[t.priority])} title={PRIORITY_UZ[t.priority]} />
                        <span className="truncate font-medium">{t.title}</span>
                      </div>
                    </td>
                    <td className="px-2 py-2" onClick={(e) => e.stopPropagation()}>
                      <select
                        className={cn("rounded px-1.5 py-0.5 text-xs font-medium outline-none [&>option]:bg-popover [&>option]:text-popover-foreground", STATUS_CLS[t.status])}
                        value={t.status}
                        onChange={(e) => move(t.id, e.target.value as TaskStatus)}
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
                    <td className="px-2 py-2 text-muted-foreground">{t.created_by?.name}</td>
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

function localStorageGet(k: string) {
  try {
    return localStorage.getItem(k)
  } catch {
    return null
  }
}
function localStorageSet(k: string, v: string) {
  try {
    localStorage.setItem(k, v)
  } catch {
    /* private rejim */
  }
}
