import { Button } from "@/components/ui/button"
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { api, type Game, type TttGame } from "@/lib/api"
import { putGame, useGame } from "@/lib/games"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bot, Flag, Gamepad2, Loader2, RotateCcw, User, UserPlus, Users, Square } from "lucide-react"
import { useMemo, useState } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"
import { LIST_AVATAR, MemberAvatar, MemberName, PresenceDot } from "./member"
import { TosqinSetup } from "./Tosqin"

const MARK = { x: "✕", o: "◯" } as const
const COLOR = {
  x: "text-sky-600 dark:text-sky-400",
  o: "text-rose-500 dark:text-rose-400",
} as const

function Player({ p, side, active }: { p: TttGame["x"]; side: "x" | "o"; active: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex min-w-0 items-center gap-1 rounded-full border px-2 py-0.5 text-xs",
        active ? "border-current bg-muted font-medium" : "border-transparent",
      )}
    >
      <b className={COLOR[side]}>{MARK[side]}</b>
      {p ? (
        <span className={cn("truncate", p.kind === "agent" && "text-agent")}>
          {p.kind === "agent" && <Bot className="mr-0.5 inline size-3" />}
          <MemberName name={p.name} />
        </span>
      ) : (
        <span className="text-muted-foreground italic">kutilmoqda…</span>
      )}
    </span>
  )
}

/** Xabar ichidagi o'yin kartasi: `[ttt:ID]`. */
export function TicTacToe({ id }: { id: number }) {
  const any = useGame(id)
  const g = any?.kind === "ttt" ? any : undefined
  const { me } = useHub()
  const [busy, setBusy] = useState<number | string | null>(null)

  if (!g)
    return (
      <div className="flex h-20 w-60 items-center gap-2 rounded-xl border px-3 text-sm text-muted-foreground">
        <Gamepad2 className="size-4" /> X-O…
      </div>
    )

  const mySide = g.x?.name === me.name ? "x" : g.o?.name === me.name ? "o" : null
  const playing = g.status === "playing"
  const myTurn = playing && mySide === g.turn
  const turnPlayer = g.turn === "x" ? g.x : g.o
  const win = new Set((g.line ?? "").split("").map(Number))
  const over = !playing && g.status !== "waiting"

  const run = async (key: number | string, f: () => Promise<TttGame | Game>) => {
    setBusy(key)
    try {
      putGame(await f())
    } catch (e: any) {
      toast.error(e.message ?? "Bajarilmadi")
    } finally {
      setBusy(null)
    }
  }

  let status: React.ReactNode
  if (g.status === "waiting") status = "Raqib kutilmoqda — kim xohlasa qo'shilsin"
  else if (playing)
    status = myTurn ? (
      <b className="text-foreground">Sizning navbatingiz</b>
    ) : (
      <span className="inline-flex items-center gap-1">
        {turnPlayer?.kind === "agent" && <Loader2 className="size-3 animate-spin" />}
        <MemberName name={turnPlayer?.name ?? "?"} />
        {turnPlayer?.kind === "agent" ? " o'ylayapti…" : " yuradi"}
      </span>
    )
  else if (g.status === "draw") status = g.resigned && g.moves === 0 ? "Bekor qilindi" : "Durang 🤝"
  else if (g.status === "stopped")
    status = g.stopped_by ? (
      <span>
        <MemberName name={g.stopped_by.name} /> o'yinni tugatdi
      </span>
    ) : (
      "O'yin tugatildi"
    )
  else {
    const w = g.status === "x" ? g.x : g.o
    status = (
      <b className="text-foreground">
        {w?.name === me.name ? (
          "Siz yutdingiz! 🎉"
        ) : (
          <>
            <MemberName name={w?.name ?? "?"} /> yutdi 🏆
          </>
        )}
        {g.resigned && <span className="font-normal text-muted-foreground"> (raqib taslim bo'ldi)</span>}
      </b>
    )
  }

  return (
    <div className="inline-flex w-64 max-w-full flex-col gap-2 rounded-xl border bg-card p-3 shadow-xs">
      <div className="flex items-center gap-1.5 text-sm font-medium">
        <Gamepad2 className="size-4 text-muted-foreground" /> X-O
        <span className="ml-auto text-xs font-normal text-muted-foreground">{g.moves} yurish</span>
      </div>
      <div className="flex flex-wrap items-center gap-1">
        <Player p={g.x} side="x" active={playing && g.turn === "x"} />
        <span className="text-xs text-muted-foreground">vs</span>
        <Player p={g.o} side="o" active={playing && g.turn === "o"} />
      </div>
      <div className="grid grid-cols-3 gap-1 self-center">
        {g.board.split("").map((c, i) => {
          const can = myTurn && c === "." && busy === null
          return (
            <button
              key={i}
              type="button"
              disabled={!can}
              aria-label={`${i + 1}-katak`}
              onClick={() => run(i, () => api.gameMove(g.id, i + 1))}
              className={cn(
                "flex size-16 items-center justify-center rounded-lg border bg-background text-3xl font-bold transition-colors",
                can && "cursor-pointer hover:bg-muted",
                win.has(i) && "border-amber-400 bg-amber-100 dark:bg-amber-900/40",
                c !== "." && COLOR[c as "x" | "o"],
              )}
            >
              {busy === i ? (
                <Loader2 className="size-5 animate-spin text-muted-foreground" />
              ) : c === "." ? (
                can && <span className="text-sm font-normal text-muted-foreground/40">{i + 1}</span>
              ) : (
                MARK[c as "x" | "o"]
              )}
            </button>
          )
        })}
      </div>
      <div className="text-center text-xs text-muted-foreground">{status}</div>
      <div className="flex flex-wrap justify-center gap-1.5 empty:hidden">
        {g.status === "waiting" && !mySide && me.kind === "human" && (
          <Button size="xs" disabled={busy !== null} onClick={() => run("join", () => api.gameAction(g.id, "join"))}>
            <UserPlus /> Qo'shilish
          </Button>
        )}
        {(playing || g.status === "waiting") && mySide && (
          <Button
            size="xs"
            variant="ghost"
            disabled={busy !== null}
            onClick={() => run("resign", () => api.gameAction(g.id, "resign"))}
          >
            <Flag /> {g.status === "waiting" ? "Bekor qilish" : "Taslim"}
          </Button>
        )}
        {playing && me.kind === "human" && (g.created_by?.name === me.name || me.is_admin) && (
          <Button
            size="xs"
            variant="ghost"
            disabled={busy !== null}
            onClick={() =>
              confirmAction({
                title: "O'yinni tugatish?",
                description: "O'yin shu holatda yopiladi, g'olib bo'lmaydi.",
                confirm: "Tugatish",
                destructive: true,
                action: () => run("stop", () => api.gameAction(g.id, "stop")),
              })
            }
          >
            <Square /> O'yinni tugatish
          </Button>
        )}
        {over && mySide && me.kind === "human" && g.x && g.o && (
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
    </div>
  )
}

/** Composer'dagi 🎮 tugma: X-O (raqib: odam, agent yoki ochiq taklif) yoki Tosiq (TosqinSetup). */
export function GameStarter({ addr }: { addr: string }) {
  const { members, me } = useHub()
  const [open, setOpen] = useState(false)
  const [first, setFirst] = useState(true)
  const [busy, setBusy] = useState(false)
  const [game, setGame] = useState<"ttt" | "tosqin">("ttt")
  const list = useMemo(
    () =>
      Object.values(members)
        .filter((m) => m.name !== me.name)
        .sort((a, b) => Number(a.kind === "human") - Number(b.kind === "human") || a.name.localeCompare(b.name)),
    [members, me.name],
  )
  if (me.kind !== "human") return null

  const start = async (opponent: string | null) => {
    setBusy(true)
    try {
      putGame(await api.createGame(addr, opponent, first))
      setOpen(false)
    } catch (e: any) {
      toast.error(e.message ?? "O'yin boshlanmadi")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        render={<Button variant="ghost" size="icon-sm" aria-label="O'yin boshlash" title="O'yin: X-O yoki Tosiq" />}
      >
        <Gamepad2 />
      </PopoverTrigger>
      <PopoverContent side="top" align="end" className="w-80 p-0">
        <div className="flex items-center gap-1 border-b px-2 py-2">
          {(["ttt", "tosqin"] as const).map((k) => (
            <Button key={k} size="xs" variant={game === k ? "secondary" : "ghost"} onClick={() => setGame(k)}>
              {k === "ttt" ? "X-O" : "Tosiq"}
            </Button>
          ))}
          {game === "ttt" && (
            <button
              type="button"
              className="ml-auto rounded-md border px-2 py-0.5 text-xs hover:bg-muted"
              onClick={() => setFirst((v) => !v)}
              title="Kim birinchi yuradi (✕)"
            >
              {first ? "Men birinchi ✕" : "Raqib birinchi ✕"}
            </button>
          )}
        </div>
        {game === "tosqin" ? (
          <TosqinSetup addr={addr} onDone={() => setOpen(false)} />
        ) : (
          <>
            <Command>
              <CommandInput placeholder="Kim bilan o'ynaysiz?" />
              <CommandList>
                <CommandEmpty>Topilmadi</CommandEmpty>
                <CommandGroup heading="Raqib">
                  <CommandItem value="__open" disabled={busy} onSelect={() => start(null)}>
                    <Users /> Ochiq o'yin — kim xohlasa qo'shiladi
                  </CommandItem>
                  {list.map((m) => (
                    <CommandItem
                      key={m.id}
                      value={`${m.name} ${m.display_name ?? ""}`}
                      disabled={busy}
                      onSelect={() => start(m.name)}
                    >
                      <MemberAvatar name={m.name} kind={m.kind} {...LIST_AVATAR} />
                      <span className="truncate font-medium">{m.name}</span>
                      {m.display_name && <span className="truncate text-xs text-muted-foreground">{m.display_name}</span>}
                      <PresenceDot state={m.state} className="ml-auto" />
                    </CommandItem>
                  ))}
                </CommandGroup>
              </CommandList>
            </Command>
            <p className="border-t px-3 py-2 text-[11px] leading-snug text-muted-foreground">
              Agent faqat Claude Code sessiyasi ochiq bo'lsa (avto-javob) yuradi. Yozish maydonida <code>/ttt @nom</code> ham
              ishlaydi.
            </p>
          </>
        )}
      </PopoverContent>
    </Popover>
  )
}
