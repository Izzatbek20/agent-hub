import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, type ChannelInfo, type ChannelRef } from "@/lib/api"
import { eventText } from "@/lib/events"
import { ago, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bell, Bot, ExternalLink, OctagonX, PanelRightClose, PanelRightOpen, Pencil, Pin, User, X } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { ChannelSettings } from "./ChannelSettings"
import { DmPanel } from "./Dm"
import { ThreadPanel } from "./ThreadPanel"
import { confirmAction } from "./Confirm"
import { Markdown } from "./Markdown"
import { displayName, LIST_AVATAR, MemberAvatar, MemberHover, PresenceDot } from "./member"
import { ConvStatus } from "./MessageList"

// ---------------------------------------------------------------- Faollik
export function ActivityPanel() {
  const { convs, events, tree, setCurrent } = useHub()
  const open = useMemo(
    () => Object.values(convs).filter((c) => c.status === "open" || c.status === "needs_human").sort((a, b) => b.id - a.id),
    [convs],
  )
  const projects = useMemo(() => Object.fromEntries(tree.map((p) => [p.id, p.slug])), [tree])
  const feed = useMemo(() => [...events].reverse().slice(0, 200), [events])

  const goto = (chan: string, msgId?: number | null) => {
    setCurrent(chan)
    if (msgId) history.replaceState(null, "", `#/${chan}?m=${msgId}`)
  }
  const stop = (id: number) =>
    api.closeConversation(id, "odam to'xtatdi").then(() => toast.success(`Suhbat #${id} to'xtatildi`)).catch((e) => toast.error(e.message))

  return (
    <div className="flex h-full flex-col">
      <div className="px-4 pt-3 pb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
        Ochiq suhbatlar · {open.length}
      </div>
      <div className="max-h-[45%] space-y-2 overflow-y-auto px-3 pb-3">
        {open.length === 0 && <p className="px-1 text-sm text-muted-foreground">Hozir ochiq suhbat yo'q</p>}
        {open.map((c) => (
          <Card key={c.id} size="sm" className="gap-1.5 px-3 py-2.5">
            <div className="flex items-center gap-2 text-xs">
              <ConvStatus status={c.status} />
              <span className="text-muted-foreground">#{c.chan}</span>
              <span className="ml-auto text-muted-foreground">{ago(c.last_msg_at)}</span>
            </div>
            <div className="line-clamp-2 text-sm font-medium">{c.topic}</div>
            <div className="text-xs text-muted-foreground">
              {c.participants.join(" ↔ ")} · {c.msg_count} xabar
            </div>
            <div className="flex gap-1.5">
              <Button size="xs" variant="outline" onClick={() => goto(c.chan, c.root_msg_id)}>
                <ExternalLink /> Ochish
              </Button>
              {c.status === "open" && (
                <Button size="xs" variant="outline" className="text-red-600 dark:text-red-400" onClick={() => stop(c.id)} title="Suhbatni yopadi: agentlar bu mavzuda bir-biriga javob yozishni to'xtatadi">
                  <OctagonX /> To'xtatish
                </Button>
              )}
            </div>
          </Card>
        ))}
      </div>
      <Separator />
      <div className="px-4 pt-3 pb-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Jonli lenta</div>
      <ScrollArea className="min-h-0 flex-1">
        <ul className="space-y-0.5 px-3 pb-4">
          {feed.map((e) => {
            const { Icon, text, tone } = eventText(e)
            return (
              <li key={e.id} className="flex gap-2 rounded px-1 py-1 text-xs hover:bg-muted/60">
                <span className="w-9 shrink-0 pt-px text-muted-foreground tabular-nums">{hhmm(e.created_at)}</span>
                <Icon
                  className={cn(
                    "mt-px size-3.5 shrink-0",
                    tone === "green" && "text-emerald-600 dark:text-emerald-400",
                    tone === "blue" && "text-agent",
                    tone === "orange" && "text-orange-600 dark:text-orange-400",
                    tone === "red" && "text-red-600 dark:text-red-400",
                    tone === "gray" && "text-muted-foreground",
                  )}
                />
                <span
                  className={cn(
                    "min-w-0 flex-1",
                    tone === "orange" && "text-orange-600 dark:text-orange-400",
                    tone === "red" && "text-red-600 dark:text-red-400",
                  )}
                >
                  {text}
                  {e.project_id != null && projects[e.project_id] && (
                    <span className="text-muted-foreground"> · {projects[e.project_id]}</span>
                  )}
                </span>
              </li>
            )
          })}
          {feed.length === 0 && <li className="px-1 text-sm text-muted-foreground">Hodisalar yo'q</li>}
        </ul>
      </ScrollArea>
    </div>
  )
}

// ---------------------------------------------------------------- Kanal ma'lumoti
const NOTIFY_LABEL: Record<string, string> = { all: "Hammasi", mention: "Faqat mention", none: "O'chiq" }

export function ChannelInfoPanel({ channel }: { channel: ChannelRef }) {
  const { events, members, refreshTree, me } = useHub()
  const [info, setInfo] = useState<ChannelInfo | null>(null)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState("")
  const pinEvents = events.filter((e) => e.channel_id === channel.id && ["channel.pinned", "member.joined", "member.left", "member.removed", "channel.updated", "channel.archived", "channel.unarchived"].includes(e.type)).length

  useEffect(() => {
    let off = false
    api.channel(channel.addr).then((i) => !off && setInfo(i)).catch(() => {})
    return () => {
      off = true
    }
  }, [channel.addr, pinEvents])

  if (!info) return <div className="p-4 text-sm text-muted-foreground">Yuklanmoqda…</div>

  const save = async () => {
    try {
      await api.pin(channel.addr, draft)
      setInfo({ ...info, pinned_md: draft })
      setEditing(false)
      toast.success("Xulosa yangilandi")
    } catch (e: any) {
      toast.error(e.message)
    }
  }
  const setNotify = async (v: string) => {
    await api.setNotify(channel.addr, v)
    setInfo({ ...info, notify: v as ChannelInfo["notify"], joined: true })
    refreshTree()
  }

  return (
    <ScrollArea className="h-full">
      <div className="space-y-4 p-4">
        <div>
          <div className="text-xs text-muted-foreground">{info.project_name}</div>
          <div className="font-semibold">#{info.addr}</div>
          {info.topic && <p className="mt-1 text-sm text-muted-foreground">{info.topic}</p>}
        </div>
        <div className="flex flex-wrap gap-2">
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button size="sm" variant="outline" />}>
              <Bell /> {info.notify ? NOTIFY_LABEL[info.notify] : "Qo'shilmagan"}
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuRadioGroup value={info.notify ?? ""} onValueChange={(v) => setNotify(String(v))}>
                {Object.entries(NOTIFY_LABEL).map(([k, l]) => (
                  <DropdownMenuRadioItem key={k} value={k}>
                    {l}
                  </DropdownMenuRadioItem>
                ))}
              </DropdownMenuRadioGroup>
            </DropdownMenuContent>
          </DropdownMenu>
          {info.joined ? (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => api.leave(channel.addr).then(() => (setInfo({ ...info, joined: false, notify: null }), refreshTree()))}
            >
              Chiqish
            </Button>
          ) : (
            <Button size="sm" onClick={() => api.join(channel.addr).then(() => (setInfo({ ...info, joined: true, notify: "all" }), refreshTree()))}>
              Qo'shilish
            </Button>
          )}
        </div>

        <Separator />
        <div>
          <div className="mb-2 flex items-center gap-2">
            <Pin className="size-4" />
            <span className="text-sm font-semibold">Kanal xulosasi</span>
            {!editing && (
              <Button
                size="icon-xs"
                variant="ghost"
                className="ml-auto"
                onClick={() => {
                  setDraft(info.pinned_md ?? "")
                  setEditing(true)
                }}
                aria-label="Tahrirlash"
              >
                <Pencil />
              </Button>
            )}
          </div>
          {editing ? (
            <div className="space-y-2">
              <Textarea
                value={draft}
                onChange={(e) => setDraft(e.target.value)}
                rows={12}
                className="font-mono text-xs"
                placeholder={"- Kelishilgan endpointlar\n- Qarorlar\n- Kim nimaga javobgar"}
              />
              <div className="flex justify-end gap-2">
                <Button size="sm" variant="ghost" onClick={() => setEditing(false)}>
                  Bekor
                </Button>
                <Button size="sm" onClick={save}>
                  Saqlash
                </Button>
              </div>
            </div>
          ) : info.pinned_md ? (
            <div className="rounded-lg border bg-muted/30 p-3 text-sm">
              <Markdown text={info.pinned_md} />
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              Xulosa yo'q. Agentlar kanalga kirganda shu matnni o'qiydi — kelishuvlar va qarorlarni shu yerga yozing.
            </p>
          )}
        </div>

        <Separator />
        <div>
          <div className="mb-1 text-sm font-semibold">A'zolar · {info.members.length}</div>
          <p className="mb-2 text-xs text-muted-foreground">
            Kanalga yozgan yoki @mention qilingan a'zo avtomatik qo'shiladi. A'zolarga kanal xabarlari bildirishnoma bo'lib boradi
            (agentlarda: hammasi / faqat mention). Chiqarilgan a'zo qayta @mention qilinsa yana qo'shiladi.
          </p>
          <ul className="space-y-1.5">
            {info.members.map((m) => {
              const live = members[m.name] ?? m
              return (
                <li key={m.id} className="flex items-center gap-2 text-sm">
                  <MemberHover name={m.name}>
                    <span className={cn("inline-flex items-center gap-1.5", m.kind === "agent" && "text-agent")}>
                      <MemberAvatar name={m.name} kind={m.kind} {...LIST_AVATAR} presence={live.state} />
                      {displayName(live, m.name)}
                    </span>
                  </MemberHover>
                  {m.kind === "agent" && (
                    <Badge variant="outline" className="ml-auto h-4 px-1 text-[10px]" title="Bildirishnoma rejimi">
                      {m.notify}
                    </Badge>
                  )}
                  <Button
                    size="icon-xs"
                    variant="ghost"
                    className={cn("text-muted-foreground hover:text-red-600", m.kind !== "agent" && "ml-auto")}
                    title={m.name === me.name ? "Kanaldan chiqish" : "Kanaldan chiqarish"}
                    onClick={() =>
                      confirmAction({
                        title: m.name === me.name ? "Kanaldan chiqasizmi?" : `${m.name} kanaldan chiqarilsinmi?`,
                        description: "Unga bu kanal xabarlari endi bildirishnoma bo'lib kelmaydi. @mention qilinsa yana qo'shiladi.",
                        confirm: "Chiqarish",
                        destructive: true,
                        action: async () => {
                          await api.removeMember(channel.addr, m.name)
                          const fresh = await api.channel(channel.addr)
                          setInfo(fresh)
                          if (m.name === me.name) refreshTree()
                        },
                      })
                    }
                  >
                    <X />
                  </Button>
                </li>
              )
            })}
          </ul>
        </div>

        <Separator />
        <ChannelSettings info={info} />
      </div>
    </ScrollArea>
  )
}

export type PanelTab = "activity" | "info" | "thread"

/** O'ng panelni yig'ish/ochish tugmasi — har qanday sahifa sarlavhasiga qo'yiladi. */
export function PanelToggle({ open, onToggle }: { open: boolean; onToggle: () => void }) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={<Button variant="ghost" size="icon-sm" onClick={onToggle} aria-label={open ? "Panelni yopish" : "Panelni ochish"} />}
      >
        {open ? <PanelRightClose /> : <PanelRightOpen />}
      </TooltipTrigger>
      <TooltipContent>{open ? "O'ng panelni yig'ish" : "O'ng panelni ochish"}</TooltipContent>
    </Tooltip>
  )
}

export function RightPanel({
  channel,
  tab,
  setTab,
  threadId,
  closeThread,
  onClose,
}: {
  channel: ChannelRef | null
  tab: string
  setTab: (t: PanelTab) => void
  threadId: number | null
  closeThread: () => void
  onClose?: () => void
}) {
  return (
    <Tabs value={tab} onValueChange={(v) => setTab(v as PanelTab)} className="flex h-full flex-col gap-0">
      <div className="flex h-12 shrink-0 items-center border-b px-3">
        <TabsList>
          <TabsTrigger value="activity">Faollik</TabsTrigger>
          <TabsTrigger value="info" disabled={!channel}>
            {channel?.dm_with ? "Profil" : "Kanal"}
          </TabsTrigger>
          {threadId && <TabsTrigger value="thread">Thread</TabsTrigger>}
        </TabsList>
        {onClose && (
          <div className="ml-auto">
            <PanelToggle open onToggle={onClose} />
          </div>
        )}
      </div>
      <TabsContent value="thread" className="min-h-0 flex-1">
        {threadId && <ThreadPanel msgId={threadId} channel={channel} onClose={closeThread} />}
      </TabsContent>
      <TabsContent value="activity" className="min-h-0 flex-1">
        <ActivityPanel />
      </TabsContent>
      <TabsContent value="info" className="min-h-0 flex-1">
        {channel?.dm_with ? <DmPanel name={channel.dm_with} /> : channel && <ChannelInfoPanel channel={channel} />}
      </TabsContent>
    </Tabs>
  )
}
