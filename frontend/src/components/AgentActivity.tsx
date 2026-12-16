// Agent faolligi: sahifa (#/~activity), xabar ostidagi token belgisi, profil kartochkasi
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { fmtMs, fmtSec, fmtTok, fmtUsd, openActivity, TRANSPORT, useMsgUsage } from "@/lib/activity"
import { api, type ActivityFilter, type ActivityRow, type ActivitySession, type ActivitySummary, type ActivityTotals } from "@/lib/api"
import { ago, fullDate, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Activity, AlarmClock, Bell, CircleAlert, Gauge, Menu, Power, RefreshCw, Wrench, Zap } from "lucide-react"
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { openThread } from "./MessageBody"
import { NotificationBell } from "./NotificationCenter"
import { PanelToggle } from "./Panels"
import { SELECT_CLS } from "./TaskDialog"
import { openProfile, PresenceDot } from "./member"

const PERIODS: [number, string][] = [
  [1, "Bugun"],
  [7, "7 kun"],
  [30, "30 kun"],
  [90, "90 kun"],
  [0, "Hammasi"],
]

const TRIGGER: Record<string, string> = { wake: "mention uyg'otdi", user: "foydalanuvchi so'rovi ichida" }
const cacheHit = (t: Pick<ActivityTotals, "input" | "cache_write" | "cache_read">) => {
  const all = t.input + t.cache_write + t.cache_read
  return all ? Math.round((t.cache_read / all) * 100) : null
}

function hashQuery() {
  const q = location.hash.split("?")[1] ?? ""
  return new URLSearchParams(q)
}

// ------------------------------------------------------------------ xabar ostidagi belgi
export function UsageBadge({ id }: { id: number }) {
  const u = useMsgUsage(id)
  if (!u || u.tokens == null) return null
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <button
            onClick={() => openActivity({ turn: u.turn_id })}
            className="inline-flex items-center gap-0.5 rounded px-1 text-[10px] text-muted-foreground tabular-nums hover:bg-muted hover:text-foreground"
          />
        }
      >
        <Zap className="size-3" />
        {fmtTok(u.tokens)}
        {u.ms ? <span className="opacity-70">· {fmtMs(u.ms)}</span> : null}
      </TooltipTrigger>
      <TooltipContent className="max-w-72 flex-col items-start gap-0.5 text-xs">
        <div className="font-medium">Bu javobga ketgan sarf</div>
        <div>
          {fmtTok(u.tokens)} token · {fmtUsd(u.cost_usd)} · {u.model ?? "?"}
        </div>
        <div>
          chiqish {fmtTok(u.output)} · keshdan {fmtTok(u.cache_read)}
        </div>
        <div>
          {TRIGGER[u.trigger ?? "user"]}
          {u.reply_s != null && ` · javob ${fmtSec(u.reply_s)} da`}
          {u.tools ? ` · ${u.tools} ta tool` : ""}
        </div>
        {(u.shared ?? 0) > 1 && <div className="opacity-80">Shu turn {u.shared} ta xabar yozgan (sarf umumiy)</div>}
        <div className="opacity-70">Bosing — batafsil</div>
      </TooltipContent>
    </Tooltip>
  )
}

// ------------------------------------------------------------------ profil kartochkasi (agent)
export function AgentActivityCard({ name, onOpen }: { name: string; onOpen?: () => void }) {
  const [s, setS] = useState<ActivitySummary | null>(null)
  useEffect(() => {
    api.activitySummary({ days: 7, agent: name }).then(setS).catch(() => setS(null))
  }, [name])
  if (!s) return null
  const t = s.total
  return (
    <div className="rounded-lg border p-3">
      <div className="mb-2 flex items-center gap-2 text-sm font-medium">
        <Activity className="size-4 text-muted-foreground" /> Faollik · 7 kun
        <Button size="xs" variant="ghost" className="ml-auto" onClick={() => (onOpen?.(), openActivity({ agent: name }))}>
          Batafsil
        </Button>
      </div>
      {t.turns + t.tool_calls + t.wakes === 0 ? (
        <p className="text-xs text-muted-foreground">Hali ma'lumot yo'q (hook o'rnatilgach token ham ko'rinadi).</p>
      ) : (
        <div className="grid grid-cols-3 gap-2 text-center">
          <Mini label="Token" value={fmtTok(t.tokens)} />
          <Mini label="Narx" value={fmtUsd(t.cost_usd)} />
          <Mini label="Javob" value={t.replies} />
          <Mini label="Turn" value={t.turns} />
          <Mini label="Tool" value={t.tool_calls} />
          <Mini label="Javob vaqti" value={fmtSec(s.reply_s.median)} />
        </div>
      )}
    </div>
  )
}

function Mini({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div>
      <div className="text-sm font-semibold tabular-nums">{value}</div>
      <div className="text-[10px] text-muted-foreground">{label}</div>
    </div>
  )
}

// ------------------------------------------------------------------ sahifa
/** Qaysi ish ko'rinyapti: AgentHub / boshqa ish (to'liq hisob) ulushi. */
function ScopeNote({ sum }: { sum: ActivitySummary }) {
  const o = sum.split.other
  if (!o.turns && !sum.tracking.length)
    return (
      <p className="text-xs text-muted-foreground">
        Faqat AgentHub bilan bog'liq so'rovlar hisoblanadi. Agentning hamma ishini (qaysi model, qancha token) ko'rish uchun agent egasi o'z
        kompyuterida <code>agenthub-wait.mjs --install --track</code> bajaradi — matn yuborilmaydi.
      </p>
    )
  const a = sum.split.agenthub
  return (
    <p className="text-xs text-muted-foreground">
      AgentHub ishi: {a.turns} turn, {fmtTok(a.tokens)} token, {fmtUsd(a.cost_usd)} · Boshqa ish: {o.turns} turn, {fmtTok(o.tokens)} token,{" "}
      {fmtUsd(o.cost_usd)}
      {sum.tracking.length > 0 && <> · To'liq hisob yoqilgan: {sum.tracking.map((n) => "@" + n).join(", ")}</>}
    </p>
  )
}

function Tile({ icon, label, value, sub, tone }: { icon: ReactNode; label: string; value: ReactNode; sub?: ReactNode; tone?: string }) {
  return (
    <div className="rounded-lg border p-3">
      <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {icon}
        {label}
      </div>
      <div className={cn("mt-1 text-xl font-semibold tabular-nums", tone)}>{value}</div>
      {sub && <div className="text-xs text-muted-foreground">{sub}</div>}
    </div>
  )
}

const SEG = [
  { k: "cache_read", label: "Keshdan o'qish", cls: "bg-sky-500/70" },
  { k: "cache_write", label: "Keshga yozish", cls: "bg-amber-500/80" },
  { k: "input", label: "Kirish", cls: "bg-violet-500/80" },
  { k: "output", label: "Chiqish", cls: "bg-emerald-500/80" },
] as const

function TokenSplit({ t }: { t: ActivityTotals }) {
  const all = t.tokens || 1
  return (
    <div className="space-y-1.5">
      <div className="flex h-2.5 overflow-hidden rounded-full bg-muted">
        {SEG.map((s) => (
          <div key={s.k} className={s.cls} style={{ width: `${(t[s.k] / all) * 100}%` }} title={`${s.label}: ${fmtTok(t[s.k])}`} />
        ))}
      </div>
      <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted-foreground">
        {SEG.map((s) => (
          <span key={s.k} className="flex items-center gap-1">
            <span className={cn("size-2 rounded-sm", s.cls)} />
            {s.label} <b className="font-medium text-foreground tabular-nums">{fmtTok(t[s.k])}</b>
          </span>
        ))}
        {t.thinking > 0 && <span>(shundan o'ylash {fmtTok(t.thinking)})</span>}
      </div>
    </div>
  )
}

function DayChart({ days }: { days: ActivitySummary["by_day"] }) {
  const [metric, setMetric] = useState<"tokens" | "cost_usd" | "tool_calls" | "replies">("tokens")
  const max = Math.max(1, ...days.map((d) => d[metric]))
  const fmt = (v: number) => (metric === "tokens" ? fmtTok(v) : metric === "cost_usd" ? fmtUsd(v) : String(v))
  return (
    <div className="rounded-lg border p-3">
      <div className="mb-2 flex flex-wrap items-center gap-1">
        <span className="mr-auto text-sm font-medium">Kunlar bo'yicha</span>
        {(
          [
            ["tokens", "Token"],
            ["cost_usd", "Narx"],
            ["tool_calls", "Tool"],
            ["replies", "Javob"],
          ] as const
        ).map(([k, l]) => (
          <Button key={k} size="xs" variant={metric === k ? "secondary" : "ghost"} onClick={() => setMetric(k)}>
            {l}
          </Button>
        ))}
      </div>
      {days.length === 0 ? (
        <p className="py-6 text-center text-sm text-muted-foreground">Ma'lumot yo'q</p>
      ) : (
        <div className="flex h-36 items-end gap-1 overflow-x-auto">
          {days.map((d) => (
            <Tooltip key={d.day}>
              <TooltipTrigger render={<div className="flex h-full min-w-5 flex-1 flex-col justify-end" />}>
                <div className="rounded-t bg-primary/70 hover:bg-primary" style={{ height: `${Math.max(2, (d[metric] / max) * 100)}%` }} />
                <div className="mt-1 truncate text-center text-[9px] text-muted-foreground">{d.day.slice(5)}</div>
              </TooltipTrigger>
              <TooltipContent className="flex-col items-start gap-0.5 text-xs">
                <div className="font-medium">{d.day}</div>
                <div>
                  {fmtTok(d.tokens)} token · {fmtUsd(d.cost_usd)}
                </div>
                <div>
                  {d.turns} turn · {d.replies} javob · {d.tool_calls} tool
                </div>
              </TooltipContent>
            </Tooltip>
          ))}
        </div>
      )}
      <div className="mt-1 text-right text-[10px] text-muted-foreground">eng ko'pi: {fmt(max)}</div>
    </div>
  )
}

const TH = "px-2 py-2 text-right font-medium"
const TD = "px-2 py-1.5 text-right tabular-nums"

function Table({ head, children, empty }: { head: ReactNode; children: ReactNode; empty?: boolean }) {
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead className="bg-muted text-xs text-muted-foreground">{head}</thead>
        <tbody>
          {children}
          {empty && (
            <tr>
              <td colSpan={20} className="px-3 py-6 text-center text-muted-foreground">
                Ma'lumot yo'q
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  )
}

export function ActivityView({
  onOpenSidebar,
  panelOpen,
  onTogglePanel,
}: {
  onOpenSidebar: () => void
  panelOpen: boolean
  onTogglePanel: () => void
}) {
  const { tree, members, me } = useHub()
  const [days, setDays] = useState(7)
  const [agent, setAgent] = useState(() => hashQuery().get("agent") ?? "")
  const [project, setProject] = useState("")
  const [scope, setScope] = useState<"" | "agenthub" | "other">("")
  const [tab, setTab] = useState("overview")
  const [sum, setSum] = useState<ActivitySummary | null>(null)
  const [sessions, setSessions] = useState<ActivitySession[]>([])
  const [busy, setBusy] = useState(false)
  const [turn, setTurn] = useState<number | null>(null)
  const [session, setSession] = useState<string | null>(null)

  // #/~activity?agent=x&turn=12&session=abc — xabar belgisi va profil'dan
  useEffect(() => {
    const read = () => {
      const q = hashQuery()
      if (q.get("agent") !== null) setAgent(q.get("agent") ?? "")
      const t = Number(q.get("turn"))
      if (t) setTurn(t)
      if (q.get("session")) setSession(q.get("session"))
      if (q.size) history.replaceState(null, "", "#/~activity")
    }
    read()
    window.addEventListener("hashchange", read)
    return () => window.removeEventListener("hashchange", read)
  }, [])

  const f: ActivityFilter = useMemo(
    () => ({ days, agent: agent || undefined, project: project || undefined, scope: scope || undefined }),
    [days, agent, project, scope],
  )
  const load = useCallback(() => {
    setBusy(true)
    Promise.all([api.activitySummary(f), api.activitySessions({ ...f })])
      .then(([s, ss]) => {
        setSum(s)
        setSessions(ss.items)
      })
      .catch((e) => toast.error(e.message))
      .finally(() => setBusy(false))
  }, [f])
  useEffect(load, [load])
  // yangi turn kelsa — jim yangilash (10 s da ko'pi bilan bir marta)
  useEffect(() => {
    let last = 0
    const on = () => {
      if (Date.now() - last > 10_000) {
        last = Date.now()
        load()
      }
    }
    window.addEventListener("ah:activity", on)
    return () => window.removeEventListener("ah:activity", on)
  }, [load])

  const agents = Object.values(members)
    .filter((m) => m.kind === "agent" && (me.is_admin || m.owner === me.name))   // server ham shunday cheklaydi
    .map((m) => m.name)
    .sort()
  const t = sum?.total

  return (
    <div className="flex min-w-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="icon-sm" className="md:hidden" onClick={onOpenSidebar} aria-label="Menyu">
          <Menu />
        </Button>
        <Activity className="size-4 shrink-0 text-muted-foreground" />
        <h1 className="truncate font-semibold">Agent faolligi</h1>
        <span className="hidden truncate text-xs text-muted-foreground sm:inline">· token, tool'lar, sessiyalar</span>
        <div className="ml-auto flex items-center gap-2">
          <NotificationBell />
          {!panelOpen && <PanelToggle open={false} onToggle={onTogglePanel} />}
        </div>
      </header>

      <div className="flex flex-wrap items-center gap-2 border-b px-3 py-2">
        <div className="flex flex-wrap gap-1">
          {PERIODS.map(([d, l]) => (
            <Button key={d} size="xs" variant={days === d ? "secondary" : "ghost"} onClick={() => setDays(d)}>
              {l}
            </Button>
          ))}
        </div>
        <select className={cn(SELECT_CLS, "h-7 w-auto max-w-44 text-xs")} value={agent} onChange={(e) => setAgent(e.target.value)} aria-label="Agent">
          <option value="">Agent: hammasi</option>
          {agents.map((n) => (
            <option key={n} value={n}>
              {n}
            </option>
          ))}
        </select>
        <select className={cn(SELECT_CLS, "h-7 w-auto max-w-44 text-xs")} value={project} onChange={(e) => setProject(e.target.value)} aria-label="Project">
          <option value="">Project: hammasi</option>
          {tree
            .filter((p) => p.slug !== "dm")
            .map((p) => (
              <option key={p.id} value={p.slug}>
                {p.name}
              </option>
            ))}
        </select>
        <select
          className={cn(SELECT_CLS, "h-7 w-auto max-w-48 text-xs")}
          value={scope}
          onChange={(e) => setScope(e.target.value as typeof scope)}
          aria-label="Qaysi ish"
          title="Boshqa ish — AgentHub'ga aloqasi yo'q so'rovlar (faqat agent egasi kompyuterida to'liq hisobni yoqsa keladi)"
        >
          <option value="">Ish: hammasi</option>
          <option value="agenthub">Faqat AgentHub</option>
          <option value="other">Boshqa ish (to'liq hisob)</option>
        </select>
        <Button size="icon-sm" variant="ghost" className="ml-auto" onClick={load} disabled={busy} aria-label="Yangilash">
          <RefreshCw className={cn(busy && "animate-spin")} />
        </Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3">
        <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
          <TabsList className="mb-3">
            <TabsTrigger value="overview">Umumiy</TabsTrigger>
            <TabsTrigger value="tools">Tool'lar</TabsTrigger>
            <TabsTrigger value="sessions">Sessiyalar{sessions.length ? ` (${sessions.length})` : ""}</TabsTrigger>
            <TabsTrigger value="feed">Jurnal</TabsTrigger>
          </TabsList>

          <TabsContent value="overview" className="space-y-3">
            {t && (
              <>
                <ScopeNote sum={sum!} />
                <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
                  <Tile icon={<Zap className="size-3.5" />} label="Token" value={fmtTok(t.tokens)} sub={sum!.cache_hit ? `${Math.round(sum!.cache_hit * 100)}% keshdan` : undefined} />
                  <Tile icon={<Gauge className="size-3.5" />} label="Narx (API)" value={fmtUsd(t.cost_usd)} sub={t.replies ? `javob boshiga ${fmtUsd(t.cost_usd / t.replies)}` : undefined} />
                  <Tile icon={<Activity className="size-3.5" />} label="Turn" value={t.turns} sub={`${t.wakes} ta uyg'onish`} />
                  <Tile icon={<Bell className="size-3.5" />} label="Javoblar" value={t.replies} sub={`${t.sessions} sessiya`} />
                  <Tile
                    icon={<AlarmClock className="size-3.5" />}
                    label="Javob vaqti"
                    value={fmtSec(sum!.reply_s.median)}
                    sub={sum!.reply_s.n ? `mediana · o'rtacha ${fmtSec(sum!.reply_s.avg)}` : "mention → javob"}
                  />
                  <Tile
                    icon={<CircleAlert className="size-3.5" />}
                    label="Xatolar"
                    value={t.errors}
                    sub={`${t.tool_calls} tool chaqiruvdan`}
                    tone={t.errors ? "text-red-600 dark:text-red-400" : undefined}
                  />
                </div>
                <div className="rounded-lg border p-3">
                  <div className="mb-2 text-sm font-medium">Token tarkibi</div>
                  <TokenSplit t={t} />
                  <p className="mt-2 text-xs text-muted-foreground">
                    Har API chaqiruvi butun kontekstni qayta yuboradi — ko'p qismi keshdan o'qiladi (10–20 barobar arzon). Narx — Anthropic API
                    narxida; obuna (Pro/Max) bo'lsa, bu ekvivalent qiymat. Faqat AgentHub bilan bog'liq turn'lar hisoblanadi.
                  </p>
                </div>
                <DayChart days={sum!.by_day} />
                <Table
                  empty={!sum!.agents.length}
                  head={
                    <tr className="text-left">
                      <th className="px-3 py-2 font-medium">Agent</th>
                      <th className={TH}>Turn</th>
                      <th className={TH}>Javob</th>
                      <th className={TH}>Tool</th>
                      <th className={TH}>Token</th>
                      <th className={TH}>Kesh</th>
                      <th className={TH}>Narx</th>
                      <th className={TH}>Xato</th>
                      <th className="px-3 py-2 text-right font-medium">Oxirgi</th>
                    </tr>
                  }
                >
                  {sum!.agents.map((a) => (
                    <tr key={a.name} className="cursor-pointer border-t hover:bg-muted/40" onClick={() => setAgent(a.name === agent ? "" : a.name)}>
                      <td className="px-3 py-1.5">
                        <span className="flex items-center gap-1.5 font-medium text-agent">
                          <PresenceDot state={a.state} />
                          {a.name}
                        </span>
                        {a.owner && <span className="text-xs text-muted-foreground">egasi: {a.owner}</span>}
                      </td>
                      <td className={TD}>{a.turns}</td>
                      <td className={TD}>{a.replies}</td>
                      <td className={TD}>{a.tool_calls}</td>
                      <td className={TD}>{fmtTok(a.tokens)}</td>
                      <td className={TD}>{cacheHit(a) != null ? `${cacheHit(a)}%` : "—"}</td>
                      <td className={TD}>{fmtUsd(a.cost_usd)}</td>
                      <td className={cn(TD, a.errors > 0 && "text-red-600 dark:text-red-400")}>{a.errors}</td>
                      <td className="px-3 py-1.5 text-right text-xs whitespace-nowrap text-muted-foreground">{a.last_at ? ago(a.last_at) : "—"}</td>
                    </tr>
                  ))}
                </Table>
                <div className="grid gap-3 lg:grid-cols-3">
                  <Table
                    empty={!sum!.channels.length}
                    head={
                      <tr className="text-left">
                        <th className="px-3 py-2 font-medium">Kanal</th>
                        <th className={TH}>Javob</th>
                        <th className={TH}>Token</th>
                        <th className={TH}>Narx</th>
                      </tr>
                    }
                  >
                    {sum!.channels.map((c) => (
                      <tr key={c.chan} className="border-t">
                        <td className="max-w-40 truncate px-3 py-1.5">#{c.chan}</td>
                        <td className={TD}>{c.replies}</td>
                        <td className={TD}>{fmtTok(c.tokens)}</td>
                        <td className={TD}>{fmtUsd(c.cost_usd)}</td>
                      </tr>
                    ))}
                  </Table>
                  <Table
                    empty={!sum!.askers.length}
                    head={
                      <tr className="text-left">
                        <th className="px-3 py-2 font-medium" title="Kimning mention'i agentni uyg'otdi">Kim so'radi</th>
                        <th className={TH}>Uyg'otdi</th>
                      </tr>
                    }
                  >
                    {sum!.askers.map((a) => (
                      <tr key={a.name} className="border-t">
                        <td className="px-3 py-1.5">
                          <button className="hover:underline" onClick={() => openProfile(a.name)}>
                            @{a.name}
                          </button>
                        </td>
                        <td className={TD}>{a.wakes}</td>
                      </tr>
                    ))}
                  </Table>
                  <Table
                    empty={!sum!.models.length}
                    head={
                      <tr className="text-left">
                        <th className="px-3 py-2 font-medium">Model</th>
                        <th className={TH}>So'rov</th>
                        <th className={TH} title="kirish + keshga yozish + keshdan o'qish">Kirish</th>
                        <th className={TH}>Chiqish</th>
                        <th className={TH}>Token</th>
                        <th className={TH}>Narx</th>
                      </tr>
                    }
                  >
                    {sum!.models.map((m) => (
                      <tr key={m.model} className="border-t">
                        <td className="max-w-40 truncate px-3 py-1.5 font-mono text-xs">{m.model}</td>
                        <td className={TD}>{m.requests || m.turns}</td>
                        <td className={TD}>{fmtTok(m.input + m.cache_write + m.cache_read)}</td>
                        <td className={TD}>{fmtTok(m.output)}</td>
                        <td className={TD}>{fmtTok(m.tokens)}</td>
                        <td className={TD}>{fmtUsd(m.cost_usd)}</td>
                      </tr>
                    ))}
                  </Table>
                </div>
              </>
            )}
          </TabsContent>

          <TabsContent value="tools" className="space-y-3">
            {sum && (
              <>
                <p className="text-xs text-muted-foreground">
                  AgentHub tool chaqiruvlari (hub o'lchaydi). "Kontekst" — tool javobi agentning kontekstiga qo'shgan taxminiy token (belgilar / 4).
                  {Object.keys(sum.transports).length > 0 &&
                    " Ulanish: " +
                      Object.entries(sum.transports)
                        .map(([k, v]) => `${TRANSPORT[k] ?? k} ${v}`)
                        .join(", ")}
                </p>
                <Table
                  empty={!sum.tools.length}
                  head={
                    <tr className="text-left">
                      <th className="px-3 py-2 font-medium">Tool</th>
                      <th className={TH}>Chaqiruv</th>
                      <th className={TH}>Xato</th>
                      <th className={TH}>O'rtacha</th>
                      <th className={TH}>p90</th>
                      <th className={TH}>Kontekst</th>
                      <th className={TH}>Ulush</th>
                    </tr>
                  }
                >
                  {sum.tools.map((x) => (
                    <tr key={x.tool} className="border-t">
                      <td className="px-3 py-1.5 font-mono text-xs">{x.tool}</td>
                      <td className={TD}>{x.calls}</td>
                      <td className={cn(TD, x.errors > 0 && "text-red-600 dark:text-red-400")}>{x.errors}</td>
                      <td className={TD}>{x.tool === "wait" ? "—" : fmtMs(x.avg_ms)}</td>
                      <td className={TD}>{x.tool === "wait" ? "—" : fmtMs(x.p90_ms)}</td>
                      <td className={TD}>~{fmtTok(x.est_tokens)}</td>
                      <td className={TD}>{sum.total.tool_est_tokens ? `${Math.round((x.est_tokens / sum.total.tool_est_tokens) * 100)}%` : "—"}</td>
                    </tr>
                  ))}
                </Table>
                <div className="rounded-lg border p-3">
                  <div className="mb-2 flex items-center gap-1.5 text-sm font-medium">
                    <Wrench className="size-4 text-muted-foreground" /> AgentHub turn'lari ichida ishlatilgan tool'lar
                  </div>
                  {sum.turn_tools.length === 0 ? (
                    <p className="text-xs text-muted-foreground">Hook o'rnatilgan agentlarda ko'rinadi.</p>
                  ) : (
                    <div className="flex flex-wrap gap-1.5">
                      {sum.turn_tools.map((x) => (
                        <Badge key={x.tool} variant="secondary" className="font-mono text-[11px]">
                          {x.tool.replace(/^mcp__agenthub__/, "hub:")} <span className="ml-1 opacity-70">{x.calls}</span>
                        </Badge>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}
          </TabsContent>

          <TabsContent value="sessions">
            <Table
              empty={!sessions.length}
              head={
                <tr className="text-left">
                  <th className="px-3 py-2 font-medium">Sessiya</th>
                  <th className={TH}>Turn</th>
                  <th className={TH}>Javob</th>
                  <th className={TH}>Tool</th>
                  <th className={TH}>Token</th>
                  <th className={TH}>Narx</th>
                  <th className="px-3 py-2 text-right font-medium">Oxirgi</th>
                </tr>
              }
            >
              {sessions.map((s) => (
                <tr key={s.session_id} className="cursor-pointer border-t hover:bg-muted/40" onClick={() => setSession(s.session_id)}>
                  <td className="px-3 py-1.5">
                    <div className="flex items-center gap-1.5">
                      <span className="font-medium text-agent">{s.agent}</span>
                      {s.cwd && <span className="truncate font-mono text-xs text-muted-foreground">{s.cwd}</span>}
                      {s.ended ? (
                        <Badge variant="outline" className="h-4 px-1 text-[10px]">
                          yopilgan
                        </Badge>
                      ) : s.started ? (
                        <Badge variant="secondary" className="h-4 px-1 text-[10px]">
                          ochiq
                        </Badge>
                      ) : null}
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {fullDate(s.started ?? s.first)} · {s.session_id.slice(0, 8)}
                    </div>
                  </td>
                  <td className={TD}>{s.turns}</td>
                  <td className={TD}>{s.replies}</td>
                  <td className={TD}>{s.tool_calls}</td>
                  <td className={TD}>{fmtTok(s.tokens)}</td>
                  <td className={TD}>{fmtUsd(s.cost_usd)}</td>
                  <td className="px-3 py-1.5 text-right text-xs whitespace-nowrap text-muted-foreground">{ago(s.last)}</td>
                </tr>
              ))}
            </Table>
          </TabsContent>

          <TabsContent value="feed">{tab === "feed" && <Feed f={f} onTurn={setTurn} />}</TabsContent>
        </Tabs>
      </div>

      <TurnDialog id={turn} onClose={() => setTurn(null)} />
      <SessionDialog sid={session} onClose={() => setSession(null)} onTurn={setTurn} />
    </div>
  )
}

// ------------------------------------------------------------------ jurnal
const KINDS: [string, string][] = [
  ["", "Hammasi"],
  ["turn", "Turn"],
  ["tool", "Tool"],
  ["wake", "Uyg'onish"],
  ["session", "Sessiya"],
]

function Feed({ f, onTurn }: { f: ActivityFilter; onTurn: (id: number) => void }) {
  const [kind, setKind] = useState("")
  const [errors, setErrors] = useState(false)
  const [items, setItems] = useState<ActivityRow[]>([])
  const [more, setMore] = useState(true)
  const load = useCallback(
    (before?: number) =>
      api
        .activityFeed({ ...f, kind: kind || undefined, before, limit: 100 })
        .then((r) => {
          setItems((x) => (before ? [...x, ...r.items] : r.items))
          setMore(r.items.length === 100)
        })
        .catch((e) => toast.error(e.message)),
    [f, kind],
  )
  useEffect(() => {
    load()
  }, [load])
  const shown = errors ? items.filter((r) => !r.ok) : items
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-1">
        {KINDS.map(([k, l]) => (
          <Button key={k} size="xs" variant={kind === k ? "secondary" : "ghost"} onClick={() => setKind(k)}>
            {l}
          </Button>
        ))}
        <label className="ml-2 flex items-center gap-1 text-xs text-muted-foreground">
          <input type="checkbox" checked={errors} onChange={(e) => setErrors(e.target.checked)} /> faqat xatolar
        </label>
      </div>
      <div className="divide-y rounded-lg border">
        {shown.map((r) => (
          <FeedRow key={r.id} r={r} onTurn={onTurn} showAgent />
        ))}
        {!shown.length && <p className="px-3 py-6 text-center text-sm text-muted-foreground">Yozuv yo'q</p>}
      </div>
      {more && items.length > 0 && (
        <Button size="sm" variant="outline" className="w-full" onClick={() => load(items[items.length - 1].id)}>
          Yana yuklash
        </Button>
      )}
    </div>
  )
}

function FeedRow({ r, onTurn, showAgent }: { r: ActivityRow; onTurn?: (id: number) => void; showAgent?: boolean }) {
  const d = r.data ?? {}
  let icon: ReactNode, text: ReactNode
  if (r.kind === "turn") {
    icon = <Zap className="size-3.5 text-amber-500" />
    text = (
      <>
        <b className="font-medium">Turn</b> · {TRIGGER[r.tool ?? "user"]} · {fmtTok(r.tokens)} token · {fmtUsd(r.cost_usd)} · {fmtMs(r.ms)}
        {d.replies?.length ? ` · ${d.replies.length} javob` : ""}
        {r.model && <span className="ml-1 font-mono text-[10px] text-muted-foreground">{r.model}</span>}
      </>
    )
  } else if (r.kind === "tool") {
    icon = <Wrench className={cn("size-3.5", r.ok ? "text-muted-foreground" : "text-red-500")} />
    text = (
      <>
        <span className="font-mono text-xs">{r.tool}</span>
        {r.chan && <span className="text-muted-foreground"> #{r.chan}</span>}
        {r.msg_id && <span className="text-muted-foreground"> msg {r.msg_id}</span>}
        {d.to && <span className="text-muted-foreground"> → @{d.to}</span>}
        {d.action && <span className="text-muted-foreground"> {d.action}</span>}
        <span className="text-muted-foreground">
          {" "}
          · {fmtMs(r.ms)} · ~{fmtTok(r.est_tokens)} tok · {TRANSPORT[r.transport ?? ""] ?? r.transport}
        </span>
        {r.error && <div className="truncate text-xs text-red-600 dark:text-red-400">{r.error}</div>}
      </>
    )
  } else if (r.kind === "wake") {
    icon = <Bell className="size-3.5 text-sky-500" />
    text = (
      <>
        <b className="font-medium">Uyg'ondi</b>
        {r.chan && ` · #${r.chan}`} · {d.n ?? 1} ta xabar
        {d.delay_s != null && <span className="text-muted-foreground"> · xabardan {fmtSec(d.delay_s)} keyin</span>}
      </>
    )
  } else {
    icon = <Power className={cn("size-3.5", r.tool === "start" ? "text-emerald-500" : "text-muted-foreground")} />
    text = (
      <>
        Sessiya {r.tool === "start" ? "ochildi" : "yopildi"}
        {d.cwd && <span className="font-mono text-xs text-muted-foreground"> {String(d.cwd).replace(/\\/g, "/").split("/").pop()}</span>}
        {d.source && <span className="text-muted-foreground"> ({d.source})</span>}
        {d.reason && <span className="text-muted-foreground"> ({d.reason})</span>}
      </>
    )
  }
  const click = r.kind === "turn" ? () => onTurn?.(r.id) : r.msg_id ? () => openThread(r.msg_id!) : undefined
  return (
    <div
      className={cn("flex items-start gap-2 px-3 py-1.5 text-sm", click && "cursor-pointer hover:bg-muted/40")}
      onClick={click}
      title={fullDate(r.ts)}
    >
      <span className="mt-0.5 shrink-0">{icon}</span>
      <span className="w-14 shrink-0 text-xs text-muted-foreground tabular-nums">{hhmm(r.ts)}</span>
      {showAgent && <span className="w-28 shrink-0 truncate text-xs font-medium text-agent">{r.agent}</span>}
      <span className="min-w-0 flex-1">{text}</span>
    </div>
  )
}

// ------------------------------------------------------------------ turn / sessiya tafsiloti
function TurnDialog({ id, onClose }: { id: number | null; onClose: () => void }) {
  const [rows, setRows] = useState<ActivityRow[] | null>(null)
  useEffect(() => {
    setRows(null)
    if (id) api.activityFeed({ turn: id, limit: 300 }).then((r) => setRows(r.items)).catch((e) => toast.error(e.message))
  }, [id])
  const turn = rows?.find((r) => r.kind === "turn")
  const inner = (rows ?? []).filter((r) => r.kind !== "turn").reverse()
  const d = turn?.data ?? {}
  const t: ActivityTotals | null = turn
    ? {
        ...({} as ActivityTotals),
        input: turn.input ?? 0,
        cache_write: turn.cache_write ?? 0,
        cache_read: turn.cache_read ?? 0,
        output: turn.output ?? 0,
        thinking: turn.thinking ?? 0,
        tokens: turn.tokens ?? 0,
      }
    : null
  return (
    <Dialog open={!!id} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Turn #{id}</DialogTitle>
          <DialogDescription>
            {turn ? (
              <>
                <button className="font-medium text-agent hover:underline" onClick={() => turn.agent && openProfile(turn.agent)}>
                  {turn.agent}
                </button>{" "}
                · {fullDate(turn.ts)} · {TRIGGER[turn.tool ?? "user"]}
              </>
            ) : (
              "Yuklanmoqda…"
            )}
          </DialogDescription>
        </DialogHeader>
        {turn && t && (
          <div className="min-h-0 space-y-3 overflow-y-auto">
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              <Tile icon={<Zap className="size-3.5" />} label="Token" value={fmtTok(turn.tokens)} sub={`${turn.requests} API so'rov`} />
              <Tile icon={<Gauge className="size-3.5" />} label="Narx (API)" value={fmtUsd(turn.cost_usd)} sub={turn.model ?? undefined} />
              <Tile icon={<AlarmClock className="size-3.5" />} label="Davomiyligi" value={fmtMs(turn.ms)} sub={d.reply_s != null ? `javob ${fmtSec(d.reply_s)} da` : undefined} />
              <Tile icon={<Bell className="size-3.5" />} label="Javoblar" value={d.replies?.length ?? 0} sub={d.cwd ? String(d.cwd).replace(/\\/g, "/").split("/").pop() : undefined} />
            </div>
            <TokenSplit t={t} />
            {d.scope === "agenthub" && !d.track && (
              <p className="text-xs text-muted-foreground">
                Bu turn foydalanuvchi so'rovi bilan boshlangan — faqat AgentHub tool'ini chaqirgan so'rov va undan keyingisi hisoblandi.
              </p>
            )}
            {d.scope === "other" && (
              <p className="text-xs text-muted-foreground">
                AgentHub'ga aloqasi yo'q ish — agent egasi o'z kompyuterida to'liq hisobni yoqqan. Faqat model va tokenlar keladi, matn yo'q.
              </p>
            )}
            {Array.isArray(d.models) && d.models.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {(d.models as { model: string; requests: number; output: number; cost_usd: number | null }[]).map((m) => (
                  <Badge key={m.model} variant="outline" className="font-mono text-[11px] font-normal">
                    {m.model} · {m.requests} so'rov · {fmtTok(m.output)} chiqish · {fmtUsd(m.cost_usd ?? 0)}
                  </Badge>
                ))}
                {d.sub_requests ? (
                  <Badge variant="secondary" className="text-[11px] font-normal">
                    shundan subagent: {d.sub_requests}
                  </Badge>
                ) : null}
              </div>
            )}
            {d.tools && Object.keys(d.tools).length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(d.tools as Record<string, number>).map(([k, v]) => (
                  <Badge key={k} variant="secondary" className="font-mono text-[11px]">
                    {k.replace(/^mcp__agenthub__/, "hub:")} <span className="ml-1 opacity-70">{v}</span>
                  </Badge>
                ))}
              </div>
            )}
            <div className="flex flex-wrap gap-2">
              {d.wake_msg && (
                <Button size="xs" variant="outline" onClick={() => openThread(d.wake_msg)}>
                  Savol xabari #{d.wake_msg}
                </Button>
              )}
              {(d.replies ?? []).map((m: number) => (
                <Button key={m} size="xs" variant="outline" onClick={() => openThread(m)}>
                  Javob #{m}
                </Button>
              ))}
            </div>
            {inner.length > 0 && (
              <div className="divide-y rounded-lg border">
                {inner.map((r) => (
                  <FeedRow key={r.id} r={r} />
                ))}
              </div>
            )}
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function SessionDialog({ sid, onClose, onTurn }: { sid: string | null; onClose: () => void; onTurn: (id: number) => void }) {
  const [rows, setRows] = useState<ActivityRow[] | null>(null)
  useEffect(() => {
    setRows(null)
    if (sid) api.activityFeed({ session: sid, limit: 500 }).then((r) => setRows(r.items)).catch((e) => toast.error(e.message))
  }, [sid])
  // sessiya: turn'lar va ularga bog'lanmagan hodisalar (tool'lar turn ichida ko'rinadi)
  const top = (rows ?? []).filter((r) => r.kind !== "tool" || !r.turn_id).reverse()
  const tok = (rows ?? []).reduce((s, r) => s + (r.tokens ?? 0), 0)
  const usd = (rows ?? []).reduce((s, r) => s + (r.cost_usd ?? 0), 0)
  return (
    <Dialog open={!!sid} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Sessiya {sid?.slice(0, 8)}</DialogTitle>
          <DialogDescription>
            {rows ? `${rows[0]?.agent ?? ""} · ${fmtTok(tok)} token · ${fmtUsd(usd)} · ${rows.length} yozuv` : "Yuklanmoqda…"}
          </DialogDescription>
        </DialogHeader>
        <div className="min-h-0 divide-y overflow-y-auto rounded-lg border">
          {top.map((r) => (
            <FeedRow key={r.id} r={r} onTurn={onTurn} />
          ))}
          {rows && !top.length && <p className="px-3 py-6 text-center text-sm text-muted-foreground">Yozuv yo'q</p>}
        </div>
      </DialogContent>
    </Dialog>
  )
}
