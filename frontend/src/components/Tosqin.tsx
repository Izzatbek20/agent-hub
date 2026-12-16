import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { api, type Game, type TosqinGame, type TosqinWall } from "@/lib/api"
import { putGame, useGame } from "@/lib/games"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bot, Flag, Gamepad2, Loader2, Maximize2, MoveRight, RotateCcw, Square, Timer, UserPlus } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { MemberName } from "./member"

const SEAT_COLOR = ["#0ea5e9", "#f43f5e", "#f59e0b", "#10b981"]
const SIDE_UZ = { S: "janub", W: "g'arb", N: "shimol", E: "sharq" } as const
const GOAL_ARROW = { S: "↑", W: "→", N: "↓", E: "←" } as const
const REASON_UZ: Record<string, string> = {
  "reached goal": "maqsadga yetdi",
  "turn limit": "yurishlar limiti tugadi",
  "nobody can act": "hech kim yura olmaydi",
  "others resigned": "qolganlar taslim bo'ldi",
  stopped: "to'xtatildi",
}
const DIR_KEY: Record<string, "up" | "down" | "left" | "right"> = {
  ArrowUp: "up",
  ArrowDown: "down",
  ArrowLeft: "left",
  ArrowRight: "right",
}
const C = 40 // SVG'da bitta katak (birlik)

type Mode = "move" | "h" | "v"

function useNow(active: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!active) return
    const t = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(t)
  }, [active])
  return now
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`

/** Taxta (SVG). interactive bo'lsa — qonuniy kataklar va devor ko'rinishi, bosish bilan yurish. */
function Board({
  g,
  mode = "move",
  onStep,
  onWall,
  myTurn,
  className,
}: {
  g: TosqinGame
  mode?: Mode
  onStep?: (to: [number, number]) => void
  onWall?: (w: TosqinWall) => void
  myTurn?: boolean
  className?: string
}) {
  const t = g.tosqin
  const n = t.size
  const svg = useRef<SVGSVGElement>(null)
  const [hover, setHover] = useState<TosqinWall | null>(null)
  const legal = myTurn && mode === "move" ? Object.values(t.legal) : []
  const wallMode = myTurn && mode !== "move" && !!onWall
  const W = n * C

  const anchor = (e: { clientX: number; clientY: number }): TosqinWall | null => {
    const el = svg.current
    const m = el?.getScreenCTM()
    if (!el || !m) return null
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse())
    const clamp = (v: number) => Math.max(0, Math.min(n - 2, v))
    if (mode === "h") return ["h", clamp(Math.round(p.y / C) - 1), clamp(Math.floor(p.x / C - 0.5))]
    return ["v", clamp(Math.floor(p.y / C - 0.5)), clamp(Math.round(p.x / C) - 1)]
  }

  const wallRect = ([o, r, c]: TosqinWall) =>
    o === "h"
      ? { x: c * C + 3, y: (r + 1) * C - 3.5, width: 2 * C - 6, height: 7 }
      : { x: (c + 1) * C - 3.5, y: r * C + 3, width: 7, height: 2 * C - 6 }

  // maqsad chetlari: har o'yinchining rangi bilan
  const goalEdge = (side: string, color: string, i: number) => {
    const e = {
      S: [0, 0, W, 0],
      N: [0, W, W, W],
      W: [W, 0, W, W],
      E: [0, 0, 0, W],
    }[side]!
    return (
      <line
        key={`g${i}`}
        x1={e[0]}
        y1={e[1]}
        x2={e[2]}
        y2={e[3]}
        stroke={color}
        strokeWidth={4}
        strokeLinecap="round"
        opacity={0.7}
      />
    )
  }

  return (
    <svg
      ref={svg}
      viewBox={`-3 -3 ${W + 6} ${W + 6}`}
      className={cn("block h-auto w-full touch-none select-none", wallMode && "cursor-crosshair", className)}
      onPointerMove={wallMode ? (e) => setHover(anchor(e)) : undefined}
      onPointerLeave={() => setHover(null)}
      onClick={
        wallMode
          ? (e) => {
              const a = anchor(e)
              if (a) onWall!(a)
            }
          : undefined
      }
      role="img"
      aria-label={`Tosiq taxtasi ${n}×${n}`}
    >
      <rect x={-3} y={-3} width={W + 6} height={W + 6} rx={8} className="fill-muted" />
      {t.seats.map((s, i) => !s.out && goalEdge(s.side, SEAT_COLOR[i], i))}
      {Array.from({ length: n * n }, (_, k) => {
        const r = Math.floor(k / n)
        const c = k % n
        return <rect key={k} x={c * C + 2} y={r * C + 2} width={C - 4} height={C - 4} rx={5} className="fill-background" />
      })}
      {legal.map(([r, c]) => (
        <g key={`l${r}-${c}`} className="cursor-pointer" onClick={() => onStep?.([r, c])}>
          <rect x={c * C + 2} y={r * C + 2} width={C - 4} height={C - 4} rx={5} fill={SEAT_COLOR[t.turn]} opacity={0.18} />
          <circle cx={(c + 0.5) * C} cy={(r + 0.5) * C} r={C * 0.12} fill={SEAT_COLOR[t.turn]} opacity={0.7} />
        </g>
      ))}
      {t.walls.map((w, i) => (
        <rect key={`w${i}`} {...wallRect(w)} rx={2} fill="#b45309" stroke="#78350f" strokeWidth={1} />
      ))}
      {wallMode && hover && <rect {...wallRect(hover)} rx={2} fill="#b45309" opacity={0.45} pointerEvents="none" />}
      {t.seats.map((s, i) =>
        s.out ? null : (
          <g key={`p${i}`} pointerEvents="none">
            <circle
              cx={(s.pos[1] + 0.5) * C}
              cy={(s.pos[0] + 0.5) * C}
              r={C * 0.33}
              fill={SEAT_COLOR[i]}
              stroke={g.status === "playing" && t.turn === i ? "currentColor" : "white"}
              strokeWidth={g.status === "playing" && t.turn === i ? 3 : 2}
            />
            <text
              x={(s.pos[1] + 0.5) * C}
              y={(s.pos[0] + 0.5) * C}
              dy="0.35em"
              textAnchor="middle"
              fontSize={C * 0.36}
              fontWeight={700}
              fill="white"
            >
              {s.letter}
            </text>
          </g>
        ),
      )}
    </svg>
  )
}

function Seats({ g, left }: { g: TosqinGame; left: number | null }) {
  const t = g.tosqin
  return (
    <div className="flex flex-col gap-1">
      {t.seats.map((s, i) => {
        const active = g.status === "playing" && t.turn === i
        const won = t.winner === i
        return (
          <div
            key={i}
            className={cn(
              "flex items-center gap-1.5 rounded-md px-1.5 py-0.5 text-xs",
              active && "bg-muted font-medium",
              s.out && "opacity-50 line-through",
            )}
          >
            <span
              className="flex size-4 shrink-0 items-center justify-center rounded-full text-[10px] font-bold text-white"
              style={{ background: SEAT_COLOR[i] }}
            >
              {s.letter}
            </span>
            <span className="min-w-0 truncate">
              {s.member ? (
                <span className={cn(s.member.kind === "agent" && "text-agent")}>
                  {s.member.kind === "agent" && <Bot className="mr-0.5 inline size-3" />}
                  <MemberName name={s.member.name} />
                </span>
              ) : (
                <span className="text-muted-foreground italic">bo'sh o'rin</span>
              )}
            </span>
            {won && <span title="G'olib">🏆</span>}
            <span
              className="ml-auto shrink-0 text-muted-foreground tabular-nums"
              title={`${SIDE_UZ[s.side]} → maqsad ${GOAL_ARROW[s.side]}`}
            >
              {GOAL_ARROW[s.side]} <span title="maqsadgacha yo'l">{s.path ?? "–"}</span> ·{" "}
              <span title="qolgan devorlar">▬{s.walls}</span>
              {active && left !== null && (
                <span className={cn("ml-1", left < 30 && "text-red-600")}>
                  <Timer className="inline size-3" /> {mmss(left)}
                </span>
              )}
            </span>
          </div>
        )
      })}
    </div>
  )
}

function statusText(g: TosqinGame, me: string, mySeat: number | null): React.ReactNode {
  const t = g.tosqin
  if (g.status === "waiting") {
    const free = t.seats.filter((s) => !s.member).length
    return `${free} ta o'rin bo'sh — kim xohlasa qo'shilsin`
  }
  if (g.status === "playing") {
    const p = t.seats[t.turn].member
    if (mySeat === t.turn) return <b className="text-foreground">Sizning navbatingiz</b>
    return (
      <span className="inline-flex items-center gap-1">
        {p?.kind === "agent" && <Loader2 className="size-3 animate-spin" />}
        <MemberName name={p?.name ?? "?"} />
        {p?.kind === "agent" ? " o'ylayapti…" : " yuradi"}
      </span>
    )
  }
  const reason = REASON_UZ[t.reason ?? ""] ?? t.reason
  if (t.reason === "stopped")
    return t.stopped_by ? (
      <span>
        <MemberName name={t.stopped_by} /> o'yinni tugatdi
      </span>
    ) : (
      "O'yin tugatildi"
    )
  if (t.winner === null) return `Durang 🤝 (${reason})`
  const w = t.seats[t.winner].member
  return (
    <b className="text-foreground">
      {w?.name === me ? (
        "Siz yutdingiz! 🎉"
      ) : (
        <>
          <MemberName name={w?.name ?? "?"} /> yutdi 🏆
        </>
      )}
      <span className="font-normal text-muted-foreground"> ({reason})</span>
    </b>
  )
}

function useActions(g: TosqinGame | undefined) {
  const [busy, setBusy] = useState<string | null>(null)
  const run = async (key: string, f: () => Promise<Game>) => {
    setBusy(key)
    try {
      putGame(await f())
    } catch (e: any) {
      toast.error(e.message ?? "Bajarilmadi")
    } finally {
      setBusy(null)
    }
  }
  return {
    busy,
    run,
    step: (to: [number, number]) => g && run("act", () => api.tosqinAct(g.id, { action: "to", to })),
    dir: (d: string) => g && run("act", () => api.tosqinAct(g.id, { action: "move", dir: d })),
    wall: (w: TosqinWall) => g && run("act", () => api.tosqinAct(g.id, { action: "wall", wall: w })),
  }
}

function Buttons({
  g,
  mySeat,
  busy,
  run,
  onOpen,
}: {
  g: TosqinGame
  mySeat: number | null
  busy: string | null
  run: ReturnType<typeof useActions>["run"]
  onOpen?: () => void
}) {
  const { me } = useHub()
  const t = g.tosqin
  const isCreator = g.created_by?.name === me.name
  const over = g.status === "finished"
  return (
    <div className="flex flex-wrap justify-center gap-1.5 empty:hidden">
      {onOpen && (
        <Button size="xs" variant={mySeat !== null && g.status === "playing" ? "default" : "outline"} onClick={onOpen}>
          <Maximize2 /> {mySeat !== null && g.status === "playing" ? "O'ynash" : "Kattalashtirish"}
        </Button>
      )}
      {g.status === "waiting" && mySeat === null && me.kind === "human" && (
        <Button size="xs" disabled={busy !== null} onClick={() => run("join", () => api.gameAction(g.id, "join"))}>
          <UserPlus /> Qo'shilish
        </Button>
      )}
      {!over && mySeat !== null && !t.seats[mySeat].out && (
        <Button
          size="xs"
          variant="ghost"
          disabled={busy !== null}
          onClick={() => run("resign", () => api.gameAction(g.id, "resign"))}
        >
          <Flag /> {g.status === "waiting" ? (isCreator ? "Bekor qilish" : "Chiqish") : "Taslim"}
        </Button>
      )}
      {/* O'yinni tugatish: boshlagan odam yoki admin, o'zi o'ynayotgan bo'lsa ham (waiting'da o'yinchi uchun "Bekor qilish" bor) */}
      {!over && me.kind === "human" && (isCreator || me.is_admin) && !(g.status === "waiting" && mySeat !== null) && (
        <Button
          size="xs"
          variant="ghost"
          disabled={busy !== null}
          onClick={() =>
            confirmAction({
              title: "O'yinni tugatish?",
              description: "O'yin shu holatda yopiladi, g'olib bo'lmaydi. Hamma (agentlar ham) “tugatildi” deb ko'radi.",
              confirm: "Tugatish",
              destructive: true,
              action: () => run("stop", () => api.gameAction(g.id, "stop")),
            })
          }
        >
          <Square /> O'yinni tugatish
        </Button>
      )}
      {over && me.kind === "human" && (mySeat !== null || isCreator) && t.seats.every((s) => s.member) && (
        <Button
          size="xs"
          variant="outline"
          disabled={busy !== null}
          onClick={() => run("rematch", () => api.gameAction(g.id, "rematch"))}
        >
          <RotateCcw /> Qayta o'ynash
        </Button>
      )}
    </div>
  )
}

/** Xabar ichidagi Tosiq kartasi: `[tosqin:ID]`. Bosilsa — katta taxta (o'ynash shu yerda). */
export function TosqinCard({ id }: { id: number }) {
  const any = useGame(id)
  const g = any?.kind === "tosqin" ? any : undefined
  const { me } = useHub()
  const [open, setOpen] = useState(false)
  const act = useActions(g)
  const left = useLeftSafe2(g)

  if (!g)
    return (
      <div className="flex h-20 w-72 items-center gap-2 rounded-xl border px-3 text-sm text-muted-foreground">
        <Gamepad2 className="size-4" /> Tosiq…
      </div>
    )
  const t = g.tosqin
  const mySeat = t.seats.findIndex((s) => s.member?.name === me.name)
  const seat = mySeat < 0 ? null : mySeat
  return (
    <div className="inline-flex w-80 max-w-full flex-col gap-2 rounded-xl border bg-card p-3 shadow-xs">
      <div className="flex items-center gap-1.5 text-sm font-medium">
        <Gamepad2 className="size-4 text-muted-foreground" /> Tosiq
        <span className="ml-auto text-xs font-normal text-muted-foreground tabular-nums">
          {t.size}×{t.size} · {t.ply}/{t.max_plies}
        </span>
      </div>
      <button
        type="button"
        className="mx-auto block w-full max-w-60 cursor-zoom-in"
        onClick={() => setOpen(true)}
        title="Katta taxtada ochish"
      >
        <Board g={g} />
      </button>
      <Seats g={g} left={left} />
      <div className="text-center text-xs text-muted-foreground">{statusText(g, me.name, seat)}</div>
      <Buttons g={g} mySeat={seat} busy={act.busy} run={act.run} onOpen={() => setOpen(true)} />
      {open && <TosqinDialog id={id} onClose={() => setOpen(false)} />}
    </div>
  )
}

const LOG_DIR: Record<string, string> = {
  up: "↑",
  down: "↓",
  left: "←",
  right: "→",
}

function TosqinDialog({ id, onClose }: { id: number; onClose: () => void }) {
  const any = useGame(id)
  const g = any?.kind === "tosqin" ? any : undefined
  const { me } = useHub()
  const [mode, setMode] = useState<Mode>("move")
  const act = useActions(g)
  const t = g?.tosqin
  const seat = t ? t.seats.findIndex((s) => s.member?.name === me.name) : -1
  const mySeat = seat < 0 ? null : seat
  const myTurn = !!g && g.status === "playing" && mySeat === t!.turn && act.busy === null
  const canWall = myTurn && mySeat !== null && t!.seats[mySeat].walls > 0

  // klaviatura: strelkalar — yurish, R — devor yo'nalishi, Esc (devor rejimida) — yurishga qaytish
  const state = useRef({ myTurn, canWall, mode, act })
  state.current = { myTurn, canWall, mode, act }
  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      const s = state.current
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return
      if (DIR_KEY[e.key] && s.myTurn) {
        e.preventDefault()
        s.act.dir(DIR_KEY[e.key])
      } else if ((e.key === "r" || e.key === "R") && s.canWall) {
        setMode((m) => (m === "h" ? "v" : "h"))
      } else if (e.key === "Escape" && s.mode !== "move") {
        e.preventDefault()
        e.stopPropagation()
        setMode("move")
      }
    }
    window.addEventListener("keydown", on, true)
    return () => window.removeEventListener("keydown", on, true)
  }, [])
  useEffect(() => {
    if (!canWall && mode !== "move") setMode("move")
  }, [canWall, mode])

  const log = useMemo(() => (t ? [...t.log].reverse() : []), [t])
  const left = useLeftSafe2(g)
  if (!g || !t) return null

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[94vh] gap-3 overflow-y-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Gamepad2 className="size-5" /> Tosiq #{g.id}
          </DialogTitle>
          <DialogDescription>
            {t.size}×{t.size} · yurish {t.ply}/{t.max_plies}
            {t.timeout
              ? ` · navbat ${t.timeout >= 60 ? `${Math.round(t.timeout / 60)} daq` : `${t.timeout} s`}`
              : " · vaqt cheklanmagan"}
          </DialogDescription>
        </DialogHeader>
        <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_16rem]">
          <div className="mx-auto w-full max-w-[34rem]">
            <Board g={g} mode={mode} myTurn={myTurn} onStep={act.step} onWall={(w) => act.wall(w)?.then(() => setMode("move"))} />
          </div>
          <div className="flex min-w-0 flex-col gap-3">
            <Seats g={g} left={left} />
            <div className="text-center text-sm text-muted-foreground">{statusText(g, me.name, mySeat)}</div>
            {mySeat !== null && g.status === "playing" && (
              <div className="flex flex-col gap-1.5">
                <div className="grid grid-cols-3 gap-1">
                  <Button
                    size="sm"
                    variant={mode === "move" ? "default" : "outline"}
                    disabled={!myTurn}
                    onClick={() => setMode("move")}
                  >
                    <MoveRight /> Yurish
                  </Button>
                  <Button
                    size="sm"
                    variant={mode === "h" ? "default" : "outline"}
                    disabled={!canWall}
                    onClick={() => setMode("h")}
                  >
                    Devor ─
                  </Button>
                  <Button
                    size="sm"
                    variant={mode === "v" ? "default" : "outline"}
                    disabled={!canWall}
                    onClick={() => setMode("v")}
                  >
                    Devor │
                  </Button>
                </div>
                <p className="text-[11px] leading-snug text-muted-foreground">
                  {mode === "move"
                    ? "Belgilangan katakni bosing yoki strelkalar. Oldingizda piyoda bo'lsa — ustidan sakraysiz."
                    : "Ariqchani bosing — devor 2 katak uzun. R — burish, Esc — yurishga qaytish. Hech kimning yo'lini butunlay yopib bo'lmaydi."}
                </p>
              </div>
            )}
            <Buttons g={g} mySeat={mySeat} busy={act.busy} run={act.run} />
            <div className="min-h-0">
              <div className="mb-1 text-xs font-medium text-muted-foreground">Yurishlar</div>
              <ol className="max-h-48 overflow-y-auto text-xs tabular-nums">
                {log.length === 0 && <li className="text-muted-foreground">hali yurish yo'q</li>}
                {log.map((e, i) => (
                  <li key={i} className="flex gap-1.5 py-0.5">
                    <span className="font-bold" style={{ color: SEAT_COLOR[e.seat] }}>
                      {t.seats[e.seat]?.letter}
                    </span>
                    {e.a === "move" && <span>→ [{e.to?.join(", ")}]</span>}
                    {e.a === "wall" && e.w && (
                      <span>
                        devor {e.w[0] === "h" ? "─" : "│"} ({e.w[1]}, {e.w[2]})
                      </span>
                    )}
                    {e.a === "pass" && (
                      <span className="text-muted-foreground">
                        o'tkazdi ({e.why === "timeout" ? "vaqt tugadi" : "yura olmadi"})
                      </span>
                    )}
                    {e.a === "resign" && <span className="text-muted-foreground">taslim bo'ldi</span>}
                  </li>
                ))}
              </ol>
            </div>
            <details className="text-[11px] leading-snug text-muted-foreground">
              <summary className="cursor-pointer">Qoidalar</summary>
              Har kim o'z tomonidan qarama-qarshi chetga (
              {Object.entries(GOAL_ARROW)
                .map(([k, v]) => `${k} ${v}`)
                .join(", ")}
              ) yuguradi. Navbatda yo bir katak yuriladi ({Object.values(LOG_DIR).join(" ")}, diagonal yo'q; oldingi katakdagi
              piyoda ustidan sakraladi), yo 2 katak uzun devor qo'yiladi. Devorlar kesishmaydi va hech kimning yo'lini butunlay
              yopmaydi. Birinchi yetgan yutadi; limit tugasa — maqsadga eng yaqini.
            </details>
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}

/** Navbat tugashiga qolgan soniya; null — vaqt cheklanmagan yoki o'yin ketmayapti. */
function useLeftSafe2(g: TosqinGame | undefined) {
  const now = useNow(!!g && g.status === "playing" && g.tosqin.timeout > 0)
  if (!g || g.status !== "playing" || !g.tosqin.timeout || !g.tosqin.turn_at) return null
  return Math.max(0, Math.round(g.tosqin.timeout - (now - Date.parse(g.tosqin.turn_at)) / 1000))
}

// ---------------------------------------------------------------- yangi o'yin (GameStarter ichida)
const SELECT =
  "h-7 w-full min-w-0 rounded-md border border-input bg-transparent px-1.5 text-xs outline-none focus-visible:border-ring dark:bg-input/30"
const SEAT_LABEL: Record<number, string[]> = {
  2: ["A · janub", "B · shimol"],
  3: ["A · janub", "B · g'arb", "C · shimol"],
  4: ["A · janub", "B · g'arb", "C · shimol", "D · sharq"],
}

export function TosqinSetup({ addr, onDone }: { addr: string; onDone: () => void }) {
  const { members, me } = useHub()
  const [players, setPlayers] = useState(2)
  const [size, setSize] = useState(8)
  const [timeout, setTimeout_] = useState(600)
  const [seats, setSeats] = useState<string[]>([me.name, ""])
  const [busy, setBusy] = useState(false)
  const list = useMemo(
    () =>
      Object.values(members).sort(
        (a, b) => Number(a.kind === "human") - Number(b.kind === "human") || a.name.localeCompare(b.name),
      ),
    [members],
  )
  const setCount = (k: number) => {
    setPlayers(k)
    setSeats((s) => Array.from({ length: k }, (_, i) => s[i] ?? ""))
  }
  const dup = seats.filter(Boolean).length !== new Set(seats.filter(Boolean)).size
  const start = async () => {
    setBusy(true)
    try {
      putGame(
        await api.createTosqin(
          addr,
          seats.map((s) => s || null),
          size,
          timeout,
        ),
      )
      onDone()
    } catch (e: any) {
      toast.error(e.message ?? "O'yin boshlanmadi")
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-col gap-2 p-3 text-xs">
      <div className="flex items-center gap-2">
        <span className="w-20 text-muted-foreground">O'yinchilar</span>
        {[2, 3, 4].map((k) => (
          <Button key={k} size="xs" variant={players === k ? "default" : "outline"} onClick={() => setCount(k)}>
            {k}
          </Button>
        ))}
      </div>
      <div className="flex items-center gap-2">
        <span className="w-20 text-muted-foreground">Taxta</span>
        <select className={SELECT} value={size} onChange={(e) => setSize(Number(e.target.value))}>
          {Array.from({ length: 13 }, (_, i) => i + 3).map((k) => (
            <option key={k} value={k}>
              {k}×{k}
              {k === 8 ? " (standart)" : ""}
            </option>
          ))}
        </select>
      </div>
      <div className="flex items-center gap-2">
        <span className="w-20 text-muted-foreground">Navbat vaqti</span>
        <select className={SELECT} value={timeout} onChange={(e) => setTimeout_(Number(e.target.value))}>
          <option value={60}>1 daqiqa</option>
          <option value={180}>3 daqiqa</option>
          <option value={600}>10 daqiqa</option>
          <option value={3600}>1 soat</option>
          <option value={0}>cheklanmagan</option>
        </select>
      </div>
      {seats.map((v, i) => (
        <div key={i} className="flex items-center gap-2">
          <span className="flex w-20 items-center gap-1 text-muted-foreground">
            <span className="size-2.5 rounded-full" style={{ background: SEAT_COLOR[i] }} />
            {SEAT_LABEL[players][i]}
          </span>
          <select className={SELECT} value={v} onChange={(e) => setSeats((s) => s.map((x, j) => (j === i ? e.target.value : x)))}>
            <option value="">bo'sh — odam qo'shiladi</option>
            {list.map((m) => (
              <option key={m.id} value={m.name}>
                {m.name === me.name ? `men (${m.name})` : `${m.kind === "agent" ? "🤖 " : ""}${m.name}`}
              </option>
            ))}
          </select>
        </div>
      ))}
      {dup && <p className="text-red-600">Bitta a'zo ikki o'rinda bo'la olmaydi</p>}
      <Button size="sm" disabled={busy || dup} onClick={start}>
        <Gamepad2 /> Boshlash
      </Button>
      <p className="text-[11px] leading-snug text-muted-foreground">
        A birinchi yuradi. Agent har navbatida uyg'onadi (token sarflanadi) — faqat Claude Code sessiyasi ochiq bo'lsa yuradi.
      </p>
    </div>
  )
}
