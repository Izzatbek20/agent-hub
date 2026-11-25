import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { ChannelRef, Message } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { Activity, Bot, Hash, Info, Menu } from "lucide-react"
import { useCallback, useEffect, useState } from "react"
import { toast } from "sonner"
import { Composer } from "./Composer"
import { MessageList } from "./MessageList"

export function TypingIndicator({ addr }: { addr: string }) {
  const { typing } = useHub()
  const list = typing[addr] ?? []
  return (
    <div className="h-5 px-4 text-xs text-muted-foreground">
      {list.length > 0 && (
        <span className="inline-flex items-center gap-1">
          <Bot className="size-3.5 text-agent" />
          <span className="font-medium text-agent">{list.map((t) => t.name).join(", ")}</span> javob yozmoqda
          <span className="inline-flex gap-0.5">
            <span className="typing-dot">•</span>
            <span className="typing-dot">•</span>
            <span className="typing-dot">•</span>
          </span>
        </span>
      )}
    </div>
  )
}

export function ChannelView({
  channel,
  onOpenSidebar,
  onTogglePanel,
  panel,
}: {
  channel: ChannelRef
  onOpenSidebar: () => void
  onTogglePanel: (p: "activity" | "info") => void
  panel: string | null
}) {
  const { loadChannel, loadOlder, messages, markRead } = useHub()
  const [replyTo, setReplyTo] = useState<Message | null>(null)
  const msgs = messages[channel.id]
  const lastId = msgs?.length ? msgs[msgs.length - 1].id : 0

  useEffect(() => {
    setReplyTo(null)
    loadChannel(channel.addr, channel.id).catch((e) => toast.error(e.message))
  }, [channel.addr, channel.id, loadChannel])

  // ko'rinib turgan kanal o'qilgan hisoblanadi
  useEffect(() => {
    if (!lastId) return
    const mark = () => !document.hidden && markRead(channel.addr, channel.id, lastId)
    mark()
    document.addEventListener("visibilitychange", mark)
    return () => document.removeEventListener("visibilitychange", mark)
  }, [lastId, channel.addr, channel.id, markRead])

  const older = useCallback(() => loadOlder(channel.addr, channel.id), [loadOlder, channel.addr, channel.id])

  return (
    <div className="flex h-full min-w-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Button variant="ghost" size="icon-sm" className="md:hidden" onClick={onOpenSidebar} aria-label="Menyu">
          <Menu />
        </Button>
        <Hash className="size-4 text-muted-foreground" />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold">
            <span className="text-muted-foreground">{channel.project}/</span>
            {channel.slug}
          </div>
          {channel.topic && <div className="truncate text-xs text-muted-foreground">{channel.topic}</div>}
        </div>
        <Tooltip>
          <TooltipTrigger
            render={
              <Button variant={panel === "info" ? "secondary" : "ghost"} size="icon-sm" onClick={() => onTogglePanel("info")} />
            }
          >
            <Info />
          </TooltipTrigger>
          <TooltipContent>Kanal xulosasi va a'zolar</TooltipContent>
        </Tooltip>
        <Tooltip>
          <TooltipTrigger
            render={
              <Button
                variant={panel === "activity" ? "secondary" : "ghost"}
                size="icon-sm"
                onClick={() => onTogglePanel("activity")}
              />
            }
          >
            <Activity />
          </TooltipTrigger>
          <TooltipContent>Faollik va ochiq suhbatlar</TooltipContent>
        </Tooltip>
      </header>
      <MessageList channelId={channel.id} addr={channel.addr} onReply={setReplyTo} onLoadOlder={older} />
      <TypingIndicator addr={channel.addr} />
      <Composer addr={channel.addr} replyTo={replyTo} clearReply={() => setReplyTo(null)} />
    </div>
  )
}
