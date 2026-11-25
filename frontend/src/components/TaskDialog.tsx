// Task yaratish / tahrirlash oynasi. Istalgan joydan: openTaskDialog({ project, task?, prefill? })
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { api, type Task, type TaskInput, type TaskPriority, type TaskStatus } from "@/lib/api"
import { STATUS_UZ } from "@/lib/events"
import { fullDate } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { MessageSquare, Trash2 } from "lucide-react"
import { useEffect, useMemo, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { MemberAvatar } from "./member"
import { openChannel } from "./Notify"

type Open = { project: string; task?: Task; prefill?: TaskInput }

export const openTaskDialog = (o: Open) => window.dispatchEvent(new CustomEvent("ah:task-open", { detail: o }))

export const STATUSES: TaskStatus[] = ["todo", "doing", "review", "done", "cancelled"]
export const PRIORITY_UZ: Record<TaskPriority, string> = { high: "Muhim", normal: "Oddiy", low: "Past" }

export const SELECT_CLS =
  "h-8 w-full min-w-0 rounded-lg border border-input bg-transparent px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30 [&>option]:bg-popover [&>option]:text-popover-foreground"

function Field({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <label className={cn("grid gap-1 text-xs font-medium text-muted-foreground", className)}>
      {label}
      {children}
    </label>
  )
}

/** Kim yozdi / kim qiladi — avatar bilan. */
export function Who({ label, m }: { label: string; m: { name: string; kind: "human" | "agent" } | null }) {
  return (
    <span className="inline-flex min-w-0 items-center gap-1.5">
      <span className="text-muted-foreground">{label}:</span>
      {m ? (
        <>
          <MemberAvatar name={m.name} kind={m.kind} size="sm" />
          <span className="truncate font-medium">{m.name}</span>
        </>
      ) : (
        <span className="text-muted-foreground italic">hech kim</span>
      )}
    </span>
  )
}

const EMPTY = { title: "", body: "", assignee: "", priority: "normal" as TaskPriority, status: "todo" as TaskStatus, due: "", chan: "" }

export function TaskDialogHost() {
  const { tree, members, me } = useHub()
  const [o, setO] = useState<Open | null>(null)
  const [f, setF] = useState(EMPTY)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<Open>).detail
      const t = d.task
      const p = d.prefill ?? {}
      setF(
        t
          ? { title: t.title, body: t.body ?? "", assignee: t.assignee?.name ?? "", priority: t.priority, status: t.status, due: t.due ?? "", chan: t.chan ?? "" }
          : { ...EMPTY, title: p.title ?? "", body: p.body ?? "", assignee: p.assignee ?? "", chan: p.chan ?? "", status: p.status ?? "todo" },
      )
      setO(d)
    }
    window.addEventListener("ah:task-open", on)
    return () => window.removeEventListener("ah:task-open", on)
  }, [])

  // ochiq task boshqa joyda o'zgarsa (agent holatini o'zgartirdi) — sarlavhadagi ma'lumot yangilansin
  useEffect(() => {
    const on = (e: Event) => {
      const p = (e as CustomEvent<{ task: Task; deleted?: boolean }>).detail
      setO((cur) => {
        if (!cur?.task || cur.task.id !== p.task.id) return cur
        if (p.deleted) {
          toast.info("Bu task o'chirildi")
          return null
        }
        return { ...cur, task: p.task }
      })
    }
    window.addEventListener("ah:task", on)
    return () => window.removeEventListener("ah:task", on)
  }, [])

  const project = tree.find((p) => p.slug === o?.project)
  const channels = (project?.channels ?? []).filter((c) => !c.archived || c.addr === f.chan)
  const people = useMemo(() => {
    const list = Object.values(members).sort((a, b) => a.name.localeCompare(b.name))
    return { humans: list.filter((m) => m.kind === "human"), agents: list.filter((m) => m.kind === "agent") }
  }, [members])

  const t = o?.task
  const set = (k: keyof typeof EMPTY) => (e: { target: { value: string } }) => setF((x) => ({ ...x, [k]: e.target.value }))

  const save = async () => {
    if (!o || !f.title.trim()) return
    setBusy(true)
    const body: TaskInput = {
      title: f.title.trim(),
      body: f.body.trim() || null,
      assignee: f.assignee || null,
      priority: f.priority,
      status: f.status,
      due: f.due || null,
      chan: f.chan || null,
    }
    try {
      if (t) await api.updateTask(t.id, body)
      else {
        const r = await api.createTask(o.project, { ...body, source_msg_id: o.prefill?.source_msg_id ?? null })
        toast.success(`task#${r.id} yaratildi` + (r.assignee ? ` — ${r.assignee.name} qiladi` : ""))
      }
      setO(null)
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }

  const remove = () =>
    t &&
    confirmAction({
      title: `task#${t.id} o'chirilsinmi?`,
      description: `"${t.title}" butunlay o'chadi. Qaytarib bo'lmaydi.`,
      confirm: "O'chirish",
      destructive: true,
      action: async () => {
        await api.deleteTask(t.id)
        setO(null)
      },
    })

  return (
    <Dialog open={!!o} onOpenChange={(v) => !v && setO(null)}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{t ? `task#${t.id}` : "Yangi task"}</DialogTitle>
          <DialogDescription>
            {project?.name ?? o?.project}
            {!t && " · kim yozgani avtomatik saqlanadi (siz)"}
          </DialogDescription>
        </DialogHeader>
        <form
          className="-mx-1 grid min-h-0 gap-3 overflow-y-auto px-1"
          onSubmit={(e) => {
            e.preventDefault()
            save()
          }}
        >
          {t && (
            <div className="grid gap-1.5 rounded-lg border bg-muted/40 p-2.5 text-sm">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5">
                <Who label="Yozdi" m={t.created_by} />
                <Who label="Qiladi" m={t.assignee} />
              </div>
              <div className="text-xs text-muted-foreground">
                Yaratildi: {fullDate(t.created_at)}
                {t.updated_at !== t.created_at && ` · o'zgartirdi: ${t.updated_by?.name ?? "?"}, ${fullDate(t.updated_at)}`}
                {t.done_at && ` · bajarildi: ${fullDate(t.done_at)}`}
              </div>
              {t.source_msg_id && t.chan && (
                <button
                  type="button"
                  className="inline-flex w-fit items-center gap-1 text-xs text-primary hover:underline"
                  onClick={() => {
                    openChannel(t.chan!, t.source_msg_id!)
                    setO(null)
                  }}
                >
                  <MessageSquare className="size-3" /> Manba xabarni ochish
                </button>
              )}
            </div>
          )}
          <Field label="Nima qilish kerak">
            <Input autoFocus={!t} value={f.title} onChange={set("title")} maxLength={255} placeholder="Masalan: Login sahifasini tuzatish" required />
          </Field>
          <Field label="Batafsil (markdown, ixtiyoriy)">
            <Textarea value={f.body} onChange={set("body")} className="max-h-64 min-h-24" placeholder="Talablar, havolalar, qabul qilish shartlari…" />
          </Field>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Kim qiladi">
              <select className={SELECT_CLS} value={f.assignee} onChange={set("assignee")}>
                <option value="">— hech kim —</option>
                <optgroup label="Odamlar">
                  {people.humans.map((m) => (
                    <option key={m.id} value={m.name}>
                      {m.name}
                      {m.name === me.name ? " (siz)" : ""}
                    </option>
                  ))}
                </optgroup>
                <optgroup label="Agentlar">
                  {people.agents.map((m) => (
                    <option key={m.id} value={m.name}>
                      {m.name}
                    </option>
                  ))}
                </optgroup>
              </select>
            </Field>
            <Field label="Holat">
              <select className={SELECT_CLS} value={f.status} onChange={set("status")}>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {STATUS_UZ[s]}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Muhimlik">
              <select className={SELECT_CLS} value={f.priority} onChange={set("priority")}>
                {(["high", "normal", "low"] as TaskPriority[]).map((p) => (
                  <option key={p} value={p}>
                    {PRIORITY_UZ[p]}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Muddat (ixtiyoriy)">
              <Input type="date" value={f.due} onChange={set("due")} />
            </Field>
            <Field label="Kanal (ixtiyoriy)" className="sm:col-span-2">
              <select className={SELECT_CLS} value={f.chan} onChange={set("chan")}>
                <option value="">— kanalga bog'lanmagan —</option>
                {channels.map((c) => (
                  <option key={c.id} value={c.addr}>
                    #{c.slug}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <button type="submit" hidden />
        </form>
        <DialogFooter className="gap-2 sm:justify-between">
          {t ? (
            <Button variant="ghost" className="text-destructive hover:text-destructive" onClick={remove}>
              <Trash2 /> O'chirish
            </Button>
          ) : (
            <span />
          )}
          <div className="flex gap-2">
            <Button variant="outline" onClick={() => setO(null)}>
              Bekor qilish
            </Button>
            <Button onClick={save} disabled={busy || !f.title.trim()}>
              {t ? "Saqlash" : "Yaratish"}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
