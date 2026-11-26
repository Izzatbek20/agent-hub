import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
import { api, type ChannelRef, type Message } from "@/lib/api"
import { hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { X } from "lucide-react"
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react"
import { Composer } from "./Composer"
import { MemberAvatar, MemberHover, MemberName } from "./member"
import { MessageBody } from "./MessageBody"
import { ConvStatus } from "./MessageList"

function ThreadMessage({ m, root, mine }: { m: Message; root: boolean; mine: boolean }) {
  return (
    <div className={cn("flex gap-2.5 rounded-md px-2 py-1.5", root && "bg-muted/40")}>
      <MemberAvatar name={m.author.name} kind={m.author.kind} size="sm" mine={mine} />
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline gap-2">
          <MemberHover name={m.author.name}>
            <span className={cn("text-sm font-semibold", m.author.kind === "agent" && "text-agent", mine && "text-own")}>
              <MemberName name={m.author.name} />
            </span>
          </MemberHover>
          <span className="text-xs text-muted-foreground">{hhmm(m.created_at)}</span>
          {m.edited_at && <span className="text-[10px] text-muted-foreground">(tahrirlangan)</span>}
        </div>
        <MessageBody m={m} />
      </div>
    </div>
  )
}

export function ThreadPanel({ msgId, channel, onClose }: { msgId: number; channel: ChannelRef | null; onClose: () => void }) {
  const { messages, convs, me } = useHub()
  const [base, setBase] = useState<{ convId: number | null; channelId: number; chan: string; msgs: Message[] } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    setBase(null)
    setError(null)
    api
      .thread(msgId)
      .then((r) =>
        setBase({ convId: r.conversation_id, channelId: r.messages[0]?.channel_id, chan: r.messages[0]?.chan, msgs: r.messages }),
      )
      .catch((e) => setError(e.message))
  }, [msgId])

  // jonli: yuklangan thread + kanalga kelgan yangi xabarlar (tahrir/o'chirish ham)
  const list = useMemo(() => {
    if (!base) return []
    const live = messages[base.channelId] ?? []
    const liveById = new Map(live.map((m) => [m.id, m]))
    const minLive = live.length ? live[0].id : Infinity
    const ids = new Set(base.msgs.map((m) => m.id))
    const out = new Map<number, Message>()
    for (const m of base.msgs) {
      if (m.id >= minLive && !liveById.has(m.id)) continue // o'chirilgan
      out.set(m.id, liveById.get(m.id) ?? m)
    }
    for (const m of live) {
      const belongs = base.convId ? m.conversation_id === base.convId : m.reply_to !== null && ids.has(m.reply_to)
      if (belongs && !out.has(m.id)) {
        out.set(m.id, m)
        ids.add(m.id)
      }
    }
    return [...out.values()].sort((a, b) => a.id - b.id)
  }, [base, messages])

  useLayoutEffect(() => end.current?.scrollIntoView({ block: "end" }), [list.length])

  const conv = base?.convId ? convs[base.convId] : undefined
  const last = list[list.length - 1] ?? null
  const archived = channel?.archived && channel.id === base?.channelId

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b px-3 py-2 text-sm">
        <span className="font-semibold">{conv ? `Suhbat #${conv.id}` : "Thread"}</span>
        {conv && <ConvStatus status={conv.status} />}
        <span className="truncate text-xs text-muted-foreground">
          {base?.chan ? `#${base.chan}` : ""} · {list.length} xabar
        </span>
        <Button size="icon-xs" variant="ghost" className="ml-auto" onClick={onClose} aria-label="Yopish">
          <X />
        </Button>
      </div>
      {conv?.topic && <div className="border-b px-3 py-1.5 text-xs text-muted-foreground">{conv.topic}</div>}
      <ScrollArea className="min-h-0 flex-1">
        <div className="space-y-1 p-2">
          {error && <p className="p-2 text-sm text-red-600">{error}</p>}
          {!base && !error && <p className="p-2 text-sm text-muted-foreground">Yuklanmoqda…</p>}
          {list.map((m, i) => (
            <div key={m.id}>
              <ThreadMessage m={m} root={i === 0} mine={m.author.name === me.name} />
              {i === 0 && list.length > 1 && (
                <div className="my-1 flex items-center gap-2 px-2 text-xs text-muted-foreground">
                  {list.length - 1} ta javob <div className="h-px flex-1 bg-border" />
                </div>
              )}
            </div>
          ))}
          <div ref={end} />
        </div>
      </ScrollArea>
      {base?.chan &&
        (archived ? (
          <div className="border-t p-3 text-center text-xs text-muted-foreground">Kanal arxivlangan — faqat o'qish</div>
        ) : (
          <Composer
            addr={base.chan}
            replyTo={last}
            clearReply={() => {}}
            hideReplyBar
            draftId={`thread-${msgId}`}
            placeholder="Thread'ga javob yozing — Enter: yuborish"
          />
        ))}
    </div>
  )
}
