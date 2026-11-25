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
import { PresenceDot } from "./member"

const MAX = 64 * 1024

function draftKey(addr: string) {
  return `agenthub.draft.${addr}`
}

export function Composer({
  addr,
  replyTo,
  clearReply,
}: {
  addr: string
  replyTo: Message | null
  clearReply: () => void
}) {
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
      setText(sessionStorage.getItem(draftKey(addr)) ?? "")
    } catch {
      setText("")
    }
    setTab("write")
    setTimeout(() => ta.current?.focus(), 0)
  }, [addr])
  useEffect(() => {
    try {
      if (text) sessionStorage.setItem(draftKey(addr), text)
      else sessionStorage.removeItem(draftKey(addr))
    } catch {
      /* e'tiborsiz */
    }
  }, [text, addr])
  useEffect(() => {
    if (replyTo) ta.current?.focus()
  }, [replyTo])

  const candidates = useMemo(() => {
    if (!mention) return []
    const q = mention.q.toLowerCase()
    return Object.values(members)
      .filter((m) => m.name !== me.name && m.name.includes(q))
      .sort((a, b) => Number(b.name.startsWith(q)) - Number(a.name.startsWith(q)) || a.name.localeCompare(b.name))
      .slice(0, 8)
  }, [mention, members, me.name])

  useEffect(() => setSel(candidates[0]?.name ?? ""), [candidates])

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

  const send = async () => {
    const body = text.trim()
    if (!body || sending) return
    if (new Blob([body]).size > MAX) return toast.error("Xabar 64 KB dan katta")
    setSending(true)
    try {
      await api.send(addr, body, replyTo?.id)
      setText("")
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
      {replyTo && (
        <div className="mb-2 flex items-center gap-2 rounded-md bg-muted px-2 py-1 text-xs">
          <CornerUpLeft className="size-3.5 shrink-0" />
          <span className="font-medium">{replyTo.author.name}</span>
          <span className="truncate text-muted-foreground">{replyTo.body.replace(/\s+/g, " ").slice(0, 120)}</span>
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
                        {m.kind === "agent" ? <Bot className="text-agent" /> : <User />}
                        <span className="font-medium">{m.name}</span>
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
              placeholder={`#${addr} ga yozing — markdown, @ bilan belgilash. Enter: yuborish, Shift+Enter: yangi qator`}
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
            {text.length > 4000 && (
              <span className="text-xs text-muted-foreground">{Math.round(new Blob([text]).size / 1024)} / 64 KB</span>
            )}
            <Button size="sm" className="ml-auto" disabled={!text.trim() || sending} onClick={send}>
              <SendHorizontal /> Yuborish
            </Button>
          </div>
        </div>
      </Tabs>
    </div>
  )
}
