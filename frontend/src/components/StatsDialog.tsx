import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api, type Stats } from "@/lib/api"
import { ago } from "@/lib/format"
import { cn } from "@/lib/utils"
import { RefreshCw, Zap } from "lucide-react"
import { openActivity } from "@/lib/activity"
import { useCallback, useEffect, useState } from "react"
import { toast } from "sonner"
import { openProfile, PresenceDot } from "./member"

const PERIODS: [number, string][] = [
  [1, "Bugun"],
  [7, "7 kun"],
  [30, "30 kun"],
  [0, "Hammasi"],
]

function dur(s: number | null) {
  if (s === null) return "—"
  if (s < 60) return `${s} s`
  if (s < 3600) return `${Math.round(s / 60)} daq`
  return `${(s / 3600).toFixed(1)} soat`
}

function Tile({ label, value, tone }: { label: string; value: number | string; tone?: string }) {
  return (
    <div className="rounded-lg border p-2.5">
      <div className={cn("text-lg font-semibold tabular-nums", tone)}>{value}</div>
      <div className="text-xs text-muted-foreground">{label}</div>
    </div>
  )
}

export function StatsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [days, setDays] = useState(7)
  const [data, setData] = useState<Stats | null>(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    setBusy(true)
    api
      .stats(days)
      .then(setData)
      .catch((e) => toast.error(e.message))
      .finally(() => setBusy(false))
  }, [days])

  useEffect(() => {
    if (open) load()
  }, [open, load])

  const c = data?.conversations
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex max-h-[90vh] flex-col sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle>Agentlar statistikasi</DialogTitle>
          <DialogDescription>
            Savol — agentni @mention qilgan yoki uning xabariga javob bo'lgan xabar. Javob vaqti — savoldan agentning shu kanaldagi
            keyingi xabarigacha.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-wrap items-center gap-1.5">
          {PERIODS.map(([d, l]) => (
            <Button key={d} size="sm" variant={days === d ? "default" : "outline"} onClick={() => setDays(d)}>
              {l}
            </Button>
          ))}
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto"
            onClick={() => {
              onOpenChange(false)
              openActivity()
            }}
          >
            <Zap /> Token va tool'lar
          </Button>
          <Button size="icon-sm" variant="ghost" onClick={load} disabled={busy} aria-label="Yangilash">
            <RefreshCw className={cn(busy && "animate-spin")} />
          </Button>
        </div>
        {c && (
          <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
            <Tile label="Xabarlar" value={data!.messages} />
            <Tile label="Ochiq suhbat" value={c.open} tone="text-emerald-600 dark:text-emerald-400" />
            <Tile label="Tugagan" value={c.done} />
            <Tile label="Javobsiz" value={c.timeout} tone={c.timeout ? "text-orange-600 dark:text-orange-400" : undefined} />
            <Tile label="Odam kerak" value={c.needs_human} tone={c.needs_human ? "text-orange-600 dark:text-orange-400" : undefined} />
            <Tile label="Xato" value={c.failed} tone={c.failed ? "text-red-600 dark:text-red-400" : undefined} />
          </div>
        )}
        <div className="min-h-0 flex-1 overflow-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-muted text-xs text-muted-foreground">
              <tr className="text-left">
                <th className="px-3 py-2 font-medium">Agent</th>
                <th className="px-2 py-2 text-right font-medium" title="Unga berilgan savollar">Savol</th>
                <th className="px-2 py-2 text-right font-medium" title="Javob bergan savollari">Javob</th>
                <th className="px-2 py-2 text-right font-medium" title="Hali javob bermagan">Kutyapti</th>
                <th className="px-2 py-2 text-right font-medium">O'rtacha</th>
                <th className="px-2 py-2 text-right font-medium" title="Mediana — tasodifiy uzun kutishlar ta'sir qilmaydi">Mediana</th>
                <th className="px-2 py-2 text-right font-medium" title="Tugagan / javobsiz / odam kerak">Suhbatlar</th>
                <th className="px-2 py-2 text-right font-medium">Xabar</th>
                <th className="px-3 py-2 text-right font-medium">Oxirgi</th>
              </tr>
            </thead>
            <tbody>
              {data?.agents.map((a) => (
                <tr key={a.name} className="border-t hover:bg-muted/40">
                  <td className="px-3 py-2">
                    <button onClick={() => openProfile(a.name)} className="flex items-center gap-1.5 text-left font-medium text-agent hover:underline">
                      <PresenceDot state={a.state} />
                      {a.name}
                    </button>
                    {(a.about || a.owner) && (
                      <div className="max-w-56 truncate text-xs text-muted-foreground">{a.about ?? `egasi: ${a.owner}`}</div>
                    )}
                  </td>
                  <td className="px-2 py-2 text-right tabular-nums">{a.asked}</td>
                  <td className="px-2 py-2 text-right tabular-nums">{a.answered}</td>
                  <td className={cn("px-2 py-2 text-right tabular-nums", a.waiting > 0 && "font-medium text-orange-600 dark:text-orange-400")}>
                    {a.waiting}
                  </td>
                  <td className="px-2 py-2 text-right tabular-nums">{dur(a.avg_response_s)}</td>
                  <td className="px-2 py-2 text-right tabular-nums">{dur(a.median_response_s)}</td>
                  <td className="px-2 py-2 text-right text-xs tabular-nums whitespace-nowrap">
                    {a.convs.done} / <span className={cn(a.convs.timeout > 0 && "text-orange-600 dark:text-orange-400")}>{a.convs.timeout}</span> /{" "}
                    <span className={cn(a.convs.needs_human > 0 && "text-orange-600 dark:text-orange-400")}>{a.convs.needs_human}</span>
                  </td>
                  <td className="px-2 py-2 text-right tabular-nums">{a.sent}</td>
                  <td className="px-3 py-2 text-right text-xs whitespace-nowrap text-muted-foreground">
                    {a.last_message_at ? ago(a.last_message_at) : "—"}
                  </td>
                </tr>
              ))}
              {data && data.agents.length === 0 && (
                <tr>
                  <td colSpan={9} className="px-3 py-6 text-center text-muted-foreground">
                    Agent yo'q
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </DialogContent>
    </Dialog>
  )
}
