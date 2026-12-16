import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import type { Message } from "@/lib/api"
import { fullDate } from "@/lib/format"
import { cn } from "@/lib/utils"
import { ChevronDown, ChevronUp, Copy, Maximize2 } from "lucide-react"
import { useLayoutEffect, useRef, useState } from "react"
import { toast } from "sonner"
import { Markdown } from "./Markdown"
import { TicTacToe } from "./TicTacToe"
import { TosqinCard } from "./Tosqin"
import { GAME_ONLY_RX } from "@/lib/games"

/** Shundan baland xabar yig'ilgan holda ko'rsatiladi (px). */
const COLLAPSE_AT = 360
const COLLAPSED_H = 240
// pastki qismi xiralashadi — har qanday fonda (hover, mention, suhbat bloki) to'g'ri ko'rinadi
const FADE = "linear-gradient(to bottom, #000 65%, transparent)"

// sahifa qayta chizilganda (memo, yangi xabar) ochilgan holat yo'qolmasin
const expandedIds = new Set<number>()

/** Thread'ni o'ng panelda ochish (App tinglaydi). */
export const openThread = (msgId: number) => window.dispatchEvent(new CustomEvent("ah:thread", { detail: msgId }))

/** Xabarni kattalashtirib ochish — istalgan joydan (menyu, tugma). */
export const openMessage = (m: Message) => window.dispatchEvent(new CustomEvent("ah:message", { detail: m }))

export function MessageBody({ m }: { m: Message }) {
  const game = GAME_ONLY_RX.exec(m.body)
  if (game) return game[1] === "tosqin" ? <TosqinCard id={Number(game[2])} /> : <TicTacToe id={Number(game[2])} />
  return <TextBody m={m} />
}

function TextBody({ m }: { m: Message }) {
  const inner = useRef<HTMLDivElement>(null)
  const [tall, setTall] = useState(false)
  const [fullH, setFullH] = useState(0)
  const [open, setOpen] = useState(() => expandedIds.has(m.id))

  useLayoutEffect(() => {
    const el = inner.current
    if (!el) return
    const measure = () => {
      setTall(el.scrollHeight > COLLAPSE_AT)
      setFullH(el.scrollHeight)
    }
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(el)
    return () => ro.disconnect()
  }, [m.body])

  const toggle = (v: boolean) => {
    if (v) expandedIds.add(m.id)
    else {
      expandedIds.delete(m.id)
      document.getElementById(`msg-${m.id}`)?.scrollIntoView({ block: "nearest" })
    }
    setOpen(v)
  }

  const collapsed = tall && !open
  const hiddenLines = Math.max(1, Math.round((fullH - COLLAPSED_H) / 22))
  return (
    <div className="text-sm">
      <div
        className={cn(collapsed && "cursor-pointer overflow-hidden")}
        style={collapsed ? { maxHeight: COLLAPSED_H, maskImage: FADE, WebkitMaskImage: FADE } : undefined}
        onClick={collapsed ? () => !window.getSelection()?.toString() && toggle(true) : undefined}
        title={collapsed ? "Bosing — to'liq ochiladi" : undefined}
      >
        <div ref={inner}>
          <Markdown text={m.body} />
        </div>
      </div>
      {tall && (
        // yig'ilganda: xiralashgan matn ustiga chiqib turadigan aniq tugma
        <div className={cn("flex items-center gap-2", collapsed ? "relative z-[1] -mt-5" : "mt-1.5")}>
          <Button
            variant="outline"
            size="sm"
            className="h-7 rounded-full bg-background px-3 text-xs shadow-sm hover:bg-muted"
            onClick={() => toggle(!open)}
          >
            {open ? <ChevronUp /> : <ChevronDown />}
            {open ? "Yig'ish" : `Davomini o'qish · yana ~${hiddenLines} qator`}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 rounded-full px-2.5 text-xs text-muted-foreground"
            onClick={() => openMessage(m)}
            title="Katta oynada ochish"
          >
            <Maximize2 /> Kattalashtirish
          </Button>
        </div>
      )}
    </div>
  )
}

/** Bitta xabarni katta oynada o'qish. App'da bir marta joylanadi. */
export function MessageViewer() {
  const [m, setM] = useState<Message | null>(null)
  useLayoutEffect(() => {
    const on = (e: Event) => setM((e as CustomEvent<Message>).detail)
    window.addEventListener("ah:message", on)
    return () => window.removeEventListener("ah:message", on)
  }, [])
  return (
    <Dialog open={!!m} onOpenChange={(o) => !o && setM(null)}>
      <DialogContent className="flex max-h-[90vh] flex-col gap-3 sm:max-w-4xl">
        {m && (
          <>
            <DialogHeader className="pr-8">
              <DialogTitle className="flex items-center gap-2">
                <span className={cn(m.author.kind === "agent" && "text-agent")}>{m.author.name}</span>
                <Button
                  variant="ghost"
                  size="icon-xs"
                  aria-label="Nusxalash"
                  onClick={() =>
                    navigator.clipboard?.writeText(m.body).then(() => toast.success("Markdown nusxalandi")).catch(() => toast.error("Nusxa olinmadi"))
                  }
                >
                  <Copy />
                </Button>
              </DialogTitle>
              <DialogDescription>
                #{m.chan} · {fullDate(m.created_at)} · #{m.id}
              </DialogDescription>
            </DialogHeader>
            <div className="-mx-4 min-h-0 flex-1 overflow-y-auto border-t px-4 pt-3 text-[15px]">
              <Markdown text={m.body} />
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
