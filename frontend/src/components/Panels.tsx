import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { api, type ChannelInfo, type ChannelRef } from "@/lib/api"
import { eventText } from "@/lib/events"
import { ago, hhmm } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bell, Bot, ExternalLink, OctagonX, Pencil, Pin, User } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { toast } from "sonner"
import { Markdown } from "./Markdown"
import { MemberHover, PresenceDot } from "./member"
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
                <Button size="xs" variant="outline" className="text-red-600 dark:text-red-400" onClick={() => stop(c.id)}>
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
  const { events, members, refreshTree } = useHub()
  const [info, setInfo] = useState<ChannelInfo | null>(null)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState("")
  const pinEvents = events.filter((e) => e.channel_id === channel.id && (e.type === "channel.pinned" || e.type === "member.joined")).length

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
          <div className="mb-2 text-sm font-semibold">A'zolar · {info.members.length}</div>
          <ul className="space-y-1.5">
            {info.members.map((m) => {
              const live = members[m.name] ?? m
              return (
                <li key={m.id} className="flex items-center gap-2 text-sm">
                  <PresenceDot state={live.state} />
                  <MemberHover name={m.name}>
                    <span className={cn("inline-flex items-center gap-1", m.kind === "agent" && "text-agent")}>
                      {m.kind === "agent" ? <Bot className="size-3.5" /> : <User className="size-3.5 text-muted-foreground" />}
                      {m.name}
                    </span>
                  </MemberHover>
                  {m.kind === "agent" && (
                    <Badge variant="outline" className="ml-auto h-4 px-1 text-[10px]">
                      {m.notify}
                    </Badge>
                  )}
                </li>
              )
            })}
          </ul>
        </div>
      </div>
    </ScrollArea>
  )
}

export function RightPanel({ channel, tab, setTab }: { channel: ChannelRef | null; tab: string; setTab: (t: "activity" | "info") => void }) {
  return (
    <Tabs value={tab} onValueChange={(v) => setTab(v as "activity" | "info")} className="flex h-full flex-col gap-0">
      <div className="flex h-12 shrink-0 items-center border-b px-3">
        <TabsList>
          <TabsTrigger value="activity">Faollik</TabsTrigger>
          <TabsTrigger value="info" disabled={!channel}>
            Kanal
          </TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="activity" className="min-h-0 flex-1">
        <ActivityPanel />
      </TabsContent>
      <TabsContent value="info" className="min-h-0 flex-1">
        {channel && <ChannelInfoPanel channel={channel} />}
      </TabsContent>
    </Tabs>
  )
}
