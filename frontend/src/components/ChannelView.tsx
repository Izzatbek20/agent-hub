import { Button } from "@/components/ui/button"
import { loadReads } from "@/lib/reads"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, type ChannelRef, type Message } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { Activity, Archive, ArchiveRestore, Hash, Info, Menu, Trash2, X } from "lucide-react"
import { useCallback, useEffect, useState } from "react"
import { toast } from "sonner"
import { Composer } from "./Composer"
import { DmTitle } from "./Dm"
import { confirmAction } from "./Confirm"
import { MessageList } from "./MessageList"
import { NotificationBell } from "./NotificationCenter"
import { PanelToggle } from "./Panels"

export function ChannelView({
  channel,
  onOpenSidebar,
  onTogglePanel,
  panel,
  onTogglePanelAll,
}: {
  channel: ChannelRef
  onOpenSidebar: () => void
  onTogglePanel: (p: "activity" | "info") => void
  panel: string | null
  onTogglePanelAll: () => void
}) {
  const { loadChannel, loadOlder, messages, markRead, members } = useHub()
  const [replyTo, setReplyTo] = useState<Message | null>(null)
  // tanlash rejimi: bir nechta xabarni birdan o'chirish
  const [selection, setSelection] = useState<Set<number> | null>(null)
  const onSelect = useCallback((id: number) => {
    setSelection((s) => {
      const next = new Set(s ?? [])
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }, [])
  useEffect(() => setSelection(null), [channel.id])
  useEffect(() => {
    if (!selection) return
    const on = (e: KeyboardEvent) => e.key === "Escape" && setSelection(null)
    window.addEventListener("keydown", on)
    return () => window.removeEventListener("keydown", on)
  }, [selection])
  const deleteSelected = () => {
    const ids = [...(selection ?? [])]
    if (!ids.length) return
    confirmAction({
      title: `${ids.length} ta xabar o'chirilsinmi?`,
      description: "Xabarlar hamma uchun o'chadi. Qaytarib bo'lmaydi.",
      confirm: "O'chirish",
      destructive: true,
      action: async () => {
        const r = await api.deleteMessages(channel.addr, ids)
        toast.success(`${r.deleted} ta xabar o'chirildi`)
        setSelection(null)
      },
    })
  }
  const selectAll = () => setSelection(new Set((msgs ?? []).map((m) => m.id)))
  const msgs = messages[channel.id]
  const lastId = msgs?.length ? msgs[msgs.length - 1].id : 0

  useEffect(() => {
    setReplyTo(null)
    loadChannel(channel.addr, channel.id).catch((e) => toast.error(e.message))
    loadReads(channel.addr, channel.id)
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
        {channel.dm_with ? (
          <DmTitle channel={channel} />
        ) : (
          <>
            <Hash className="size-4 text-muted-foreground" />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-semibold">
                <span className="text-muted-foreground">{channel.project}/</span>
                {channel.slug}
              </div>
              {channel.topic && <div className="truncate text-xs text-muted-foreground">{channel.topic}</div>}
            </div>
          </>
        )}
        <Tooltip>
          <TooltipTrigger
            render={
              <Button variant={panel === "info" ? "secondary" : "ghost"} size="icon-sm" onClick={() => onTogglePanel("info")} />
            }
          >
            <Info />
          </TooltipTrigger>
          <TooltipContent>{channel.dm_with ? "Profil va agentlar" : "Kanal xulosasi va a'zolar"}</TooltipContent>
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
        <NotificationBell />
        {!panel && <PanelToggle open={false} onToggle={onTogglePanelAll} />}
      </header>
      {selection && (
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b bg-destructive/5 px-3 py-1.5 text-sm">
          <span className="font-medium">{selection.size} ta tanlandi</span>
          <span className="hidden text-xs text-muted-foreground sm:inline">— xabarlarni bosib belgilang</span>
          <Button size="xs" variant="ghost" className="ml-auto" onClick={selectAll}>
            Hammasini tanlash
          </Button>
          <Button size="xs" variant="destructive" disabled={!selection.size} onClick={deleteSelected}>
            <Trash2 /> O'chirish
          </Button>
          <Button size="xs" variant="outline" onClick={() => setSelection(null)}>
            <X /> Bekor
          </Button>
        </div>
      )}
      <MessageList
        channelId={channel.id}
        addr={channel.addr}
        onReply={setReplyTo}
        onLoadOlder={older}
        selection={selection}
        onSelect={onSelect}
      />
      {channel.archived ? (
        <div className="flex items-center justify-center gap-3 border-t bg-muted/40 px-4 py-3 text-sm text-muted-foreground">
          <Archive className="size-4" />
          Bu kanal arxivlangan — faqat o'qish mumkin.
          <Button
            size="sm"
            variant="outline"
            onClick={() =>
              api
                .archiveChannel(channel.addr, false)
                .then(() => toast.success("Kanal arxivdan chiqarildi"))
                .catch((e) => toast.error(e.message))
            }
          >
            <ArchiveRestore /> Arxivdan chiqarish
          </Button>
        </div>
      ) : (
        <Composer
          addr={channel.addr}
          replyTo={replyTo}
          clearReply={() => setReplyTo(null)}
          placeholder={
            channel.dm_with
              ? members[channel.dm_with]?.kind === "agent"
                ? `@${channel.dm_with} ga shaxsiy xabar — @ shart emas, har xabar agentga boradi. Enter: yuborish, Shift+Enter: yangi qator`
                : `@${channel.dm_with} ga shaxsiy xabar — agentlarni @nom bilan chaqiring. Enter: yuborish, Shift+Enter: yangi qator`
              : undefined
          }
        />
      )}
    </div>
  )
}
