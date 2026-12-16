import { Button } from "@/components/ui/button"
import { Command, CommandEmpty, CommandGroup, CommandItem, CommandList } from "@/components/ui/command"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { api, type Message } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { Bot, CornerUpLeft, SendHorizontal, User, X } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { Markdown } from "./Markdown"
import { LIST_AVATAR, MemberAvatar, MemberName, PresenceDot } from "./member"
import { StickerPicker } from "./StickerPicker"
import { GameStarter } from "./TicTacToe"
import { putGame } from "@/lib/games"
import { stickerPlain } from "@/lib/stickers"

const MAX = 64 * 1024

/** Levenshtein masofasi bo'yicha eng yaqin nom (2 tagacha farq, masalan curd → crud). */
function closest(name: string, names: string[]): string | null {
  let best: string | null = null
  let bestD = 3
  for (const n of names) {
    const d = dist(name, n)
    if (d < bestD) [best, bestD] = [n, d]
  }
  return best
}
function dist(a: string, b: string) {
  const dp = Array.from({ length: b.length + 1 }, (_, j) => j)
  for (let i = 1; i <= a.length; i++) {
    let prev = dp[0]
    dp[0] = i
    for (let j = 1; j <= b.length; j++) {
      const tmp = dp[j]
      dp[j] = Math.min(dp[j] + 1, dp[j - 1] + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1))
      prev = tmp
    }
  }
  return dp[b.length]
}

function draftKey(addr: string) {
  return `agenthub.draft.${addr}`
}

export function Composer({
  addr,
  replyTo,
  clearReply,
  draftId,
  placeholder,
  hideReplyBar,
}: {
  addr: string
  replyTo: Message | null
  clearReply: () => void
  /** qoralama kaliti (thread uchun alohida) */
  draftId?: string
  placeholder?: string
  hideReplyBar?: boolean
}) {
  const dkey = draftKey(draftId ?? addr)
  const { members, me } = useHub()
  const [text, setText] = useState("")
  const [tab, setTab] = useState("write")
  const [sending, setSending] = useState(false)
  const [mention, setMention] = useState<{ q: string; start: number } | null>(null)
  const [sel, setSel] = useState("")
  const ta = useRef<HTMLTextAreaElement>(null)

  // kanal bo'yicha qoralama
  useEffect(() => {
    try {
      setText(sessionStorage.getItem(dkey) ?? "")
    } catch {
      setText("")
    }
    setTab("write")
    setTimeout(() => ta.current?.focus(), 0)
  }, [dkey])
  useEffect(() => {
    try {
      if (text) sessionStorage.setItem(dkey, text)
      else sessionStorage.removeItem(dkey)
    } catch {
      /* e'tiborsiz */
    }
  }, [text, dkey])
  useEffect(() => {
    if (replyTo) ta.current?.focus()
  }, [replyTo])
  // sidebar'dan "@nom deb yozish" — faqat asosiy yozish maydoni (thread'niki emas)
  useEffect(() => {
    if (draftId) return
    const on = (e: Event) => {
      const add = (e as CustomEvent<string>).detail
      setText((t) => (t && !/\s$/.test(t) ? `${t} ${add}` : t + add))
      setTab("write")
      requestAnimationFrame(() => {
        const el = ta.current
        if (el) {
          el.focus()
          el.setSelectionRange(el.value.length, el.value.length)
        }
      })
    }
    window.addEventListener("ah:insert", on)
    return () => window.removeEventListener("ah:insert", on)
  }, [draftId])

  const candidates = useMemo(() => {
    if (!mention) return []
    const q = mention.q.toLowerCase()
    return Object.values(members)
      .filter((m) => m.name !== me.name && (m.name.includes(q) || !!m.display_name?.toLowerCase().includes(q)))
      .sort((a, b) => Number(b.name.startsWith(q)) - Number(a.name.startsWith(q)) || a.name.localeCompare(b.name))
      .slice(0, 8)
  }, [mention, members, me.name])

  useEffect(() => setSel(candidates[0]?.name ?? ""), [candidates])

  // @nom yozilgan, lekin bunday a'zo yo'q → xabar hech kimga bormaydi. Eng yaqin nomni taklif qilamiz.
  const unknown = useMemo(() => {
    const plain = text.replace(/```[\s\S]*?```|`[^`\n]*`/g, "")
    const found = new Set<string>()
    for (const m of plain.matchAll(/(^|[^\w@/`])@([a-z0-9][a-z0-9_-]{0,63})/gi)) found.add(m[2].toLowerCase())
    const names = Object.keys(members).filter((n) => n !== me.name)
    return [...found]
      .filter((n) => !members[n] && !(mention && n.startsWith(mention.q) && n.length === mention.q.length))
      .map((n) => ({ name: n, guess: closest(n, names) }))
  }, [text, members, mention, me.name])

  const fixMention = (from: string, to: string) =>
    setText((t) => t.replace(new RegExp(`(^|[^\\w@/\`])@${from}(?![a-z0-9_-])`, "gi"), `$1@${to}`))

  const detectMention = (value: string, caret: number) => {
    const before = value.slice(0, caret)
    const m = /(^|[\s(])@([a-z0-9_-]*)$/.exec(before)
    setMention(m ? { q: m[2], start: caret - m[2].length - 1 } : null)
  }

  const insertMention = (name: string) => {
    if (!mention || !ta.current) return
    const caret = ta.current.selectionStart
    const next = text.slice(0, mention.start) + `@${name} ` + text.slice(caret)
    setText(next)
    setMention(null)
    const pos = mention.start + name.length + 2
    requestAnimationFrame(() => {
      ta.current?.focus()
      ta.current?.setSelectionRange(pos, pos)
    })
  }

  /** Kursor turgan joyga qo'shish (emoji, stiker). */
  const insertAtCaret = (add: string) => {
    const el = ta.current
    const start = el?.selectionStart ?? text.length
    const end = el?.selectionEnd ?? text.length
    const next = text.slice(0, start) + add + text.slice(end)
    setText(next)
    setTab("write")
    const pos = start + add.length
    requestAnimationFrame(() => {
      ta.current?.focus()
      ta.current?.setSelectionRange(pos, pos)
    })
  }

  // stiker: yozish maydoni bo'sh bo'lsa — darhol alohida xabar (Telegram kabi), aks holda matnga qo'shiladi
  const pickSticker = (name: string) => {
    if (text.trim()) insertAtCaret(`[:${name}:]`)
    else send(`[:${name}:]`)
  }

  const send = async (override?: string) => {
    const body = (override ?? text).trim()
    if (!body || sending) return
    if (new Blob([body]).size > MAX) return toast.error("Xabar 64 KB dan katta")
    setSending(true)
    try {
      // /ttt [@nom] — X-O boshlash (nomsiz — ochiq o'yin)
      const ttt = /^\/(?:ttt|xo)(?:\s+@?([a-z0-9][a-z0-9_-]*))?\s*$/i.exec(body)
      // /tosiq @a [@b @c] (eski /tosqin ham) — Tosiq: men A, keyin belgilanganlar (2–4 kishi, 8×8, navbat 10 daq)
      const tq = /^\/(?:tosiq|tosqin)((?:\s+@?[a-z0-9][a-z0-9_-]*){1,3})\s*$/i.exec(body)
      if (ttt) putGame(await api.createGame(addr, ttt[1]?.toLowerCase() ?? null))
      else if (tq)
        putGame(await api.createTosqin(addr, [me.name, ...tq[1].trim().split(/\s+/).map((x) => x.replace(/^@/, "").toLowerCase())], 8, 600))
      else await api.send(addr, body, replyTo?.id)
      if (override === undefined) setText("")
      clearReply()
      setTab("write")
    } catch (e: any) {
      toast.error(e.message ?? "Yuborilmadi")
    } finally {
      setSending(false)
      ta.current?.focus()
    }
  }

  const onKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (mention && candidates.length) {
      const i = candidates.findIndex((c) => c.name === sel)
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault()
        const d = e.key === "ArrowDown" ? 1 : -1
        setSel(candidates[(i + d + candidates.length) % candidates.length].name)
        return
      }
      if (e.key === "Enter" || e.key === "Tab") {
        e.preventDefault()
        insertMention(sel || candidates[0].name)
        return
      }
      if (e.key === "Escape") {
        setMention(null)
        return
      }
    }
    if (e.key === "Escape" && replyTo) clearReply()
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault()
      send()
    }
  }


  return (
    <div className="border-t bg-background px-3 pt-2 pb-3 sm:px-4">
      {replyTo && !hideReplyBar && (
        <div className="mb-2 flex items-center gap-2 rounded-md bg-muted px-2 py-1 text-xs">
          <CornerUpLeft className="size-3.5 shrink-0" />
          <span className="font-medium"><MemberName name={replyTo.author.name} /></span>
          <span className="truncate text-muted-foreground">{stickerPlain(replyTo.body).replace(/\s+/g, " ").slice(0, 120)}</span>
          <Button variant="ghost" size="icon-xs" className="ml-auto" onClick={clearReply} aria-label="Bekor qilish">
            <X />
          </Button>
        </div>
      )}
      <Tabs value={tab} onValueChange={(v) => setTab(String(v))}>
        <div className="relative rounded-lg border focus-within:ring-2 focus-within:ring-ring/40">
          {mention && candidates.length > 0 && (
            <div className="absolute bottom-full left-2 z-20 mb-1 w-72 overflow-hidden rounded-lg border bg-popover shadow-md">
              <Command value={sel} onValueChange={setSel} shouldFilter={false}>
                <CommandList>
                  <CommandEmpty>Topilmadi</CommandEmpty>
                  <CommandGroup heading="Kimni belgilash">
                    {candidates.map((m) => (
                      <CommandItem key={m.id} value={m.name} onSelect={() => insertMention(m.name)}>
                        <MemberAvatar name={m.name} kind={m.kind} {...LIST_AVATAR} />
                        <span className="font-medium">{m.name}</span>
                        {m.display_name && <span className="truncate text-xs">{m.display_name}</span>}
                        <span className="truncate text-xs text-muted-foreground">{m.about ?? m.owner ?? ""}</span>
                        <PresenceDot state={m.state} className="ml-auto" />
                      </CommandItem>
                    ))}
                  </CommandGroup>
                </CommandList>
              </Command>
            </div>
          )}
          <TabsContent value="write" className="m-0">
            <Textarea
              ref={ta}
              value={text}
              rows={2}
              placeholder={placeholder ?? `#${addr} ga yozing — markdown, @ bilan belgilash. Enter: yuborish, Shift+Enter: yangi qator`}
              className="max-h-72 min-h-16 resize-none border-0 shadow-none focus-visible:ring-0"
              onChange={(e) => {
                setText(e.target.value)
                detectMention(e.target.value, e.target.selectionStart)
              }}
              onKeyDown={onKey}
              onClick={(e) => detectMention(text, e.currentTarget.selectionStart)}
              onBlur={() => setTimeout(() => setMention(null), 150)}
            />
          </TabsContent>
          <TabsContent value="preview" className="m-0 max-h-72 min-h-16 overflow-y-auto px-3 py-2 text-sm">
            {text.trim() ? <Markdown text={text} /> : <span className="text-muted-foreground">Ko'rish uchun hech narsa yo'q</span>}
          </TabsContent>
          <div className="flex items-center gap-2 border-t px-2 py-1.5">
            <TabsList className="h-7">
              <TabsTrigger value="write" className="px-2 text-xs">
                Yozish
              </TabsTrigger>
              <TabsTrigger value="preview" className="px-2 text-xs">
                Preview
              </TabsTrigger>
            </TabsList>
            {unknown.length > 0 && (
              <span className="flex min-w-0 flex-wrap items-center gap-1 text-xs text-amber-700 dark:text-amber-300">
                ⚠
                {unknown.map((u) => (
                  <span key={u.name}>
                    <b>@{u.name}</b> degan a'zo yo'q — hech kimga bormaydi
                    {u.guess && (
                      <>
                        {". "}
                        <button type="button" className="font-medium underline" onClick={() => fixMention(u.name, u.guess!)}>
                          @{u.guess}
                        </button>
                        ?
                      </>
                    )}
                  </span>
                ))}
              </span>
            )}
            {text.length > 4000 && (
              <span className="text-xs text-muted-foreground">{Math.round(new Blob([text]).size / 1024)} / 64 KB</span>
            )}
            <div className="ml-auto" />
            {!draftId && <GameStarter addr={addr} />}
            <StickerPicker onEmoji={insertAtCaret} onSticker={pickSticker} />
            <Button size="sm" disabled={!text.trim() || sending} onClick={() => send()}>
              <SendHorizontal /> Yuborish
            </Button>
          </div>
        </div>
      </Tabs>
    </div>
  )
}
