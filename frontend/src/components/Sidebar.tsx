import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { api, auth, type ChannelRef, type Member } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Archive, ArchiveRestore, AtSign, CheckCheck, Copy, Eraser, FolderPen, Pencil, Trash2, Bell, ChartColumn, ChevronRight, IdCard, KeyRound, ShieldCheck, User, Hash, LayoutList, ListTodo, LogOut, Moon, Plus, Search, Sun, UserPlus, Wifi, WifiOff } from "lucide-react"
import { useMemo, useState } from "react"
import { MemberHover, PresenceDot, openProfile } from "./member"
import { clearChannel, deleteChannel, deleteProject, editChannel, editProject, toggleArchive } from "./ChannelSettings"
import { insertToComposer, RightMenu, type MenuAct } from "./RightMenu"
import { toast } from "sonner"

const copyText = (t: string) => navigator.clipboard?.writeText(t).then(() => toast.success("Nusxalandi")).catch(() => toast.error("Nusxa olinmadi"))

export function Sidebar({
  onNavigate,
  onNewProject,
  onNewChannel,
  onAddMember,
  onSettings,
  onStats,
  onPassword,
  onResetPassword,
  onSearch,
  dark,
  toggleTheme,
}: {
  onNavigate: () => void
  onNewProject: () => void
  onNewChannel: (project: string) => void
  onAddMember: () => void
  onSettings: () => void
  onStats: () => void
  onPassword: () => void
  onResetPassword: () => void
  onSearch: () => void
  dark: boolean
  toggleTheme: () => void
}) {
  const { tree, current, setCurrent, members, me, connected, markRead, openTasks } = useHub()
  const open = (addr: string) => {
    setCurrent(addr)
    onNavigate()
  }
  const chanActs = (c: ChannelRef): MenuAct[] => [
    { label: "Ochish", icon: <Hash />, run: () => open(c.addr) },
    { label: "O'qildi deb belgilash", icon: <CheckCheck />, run: () => markRead(c.addr, c.id, c.last_id), hidden: !c.unread },
    { label: "Manzilni nusxalash", icon: <Copy />, run: () => copyText(c.addr) },
    { label: "Kanalni tahrirlash", icon: <Pencil />, run: () => editChannel(c), sep: true },
    { label: c.archived ? "Arxivdan chiqarish" : "Arxivlash", icon: c.archived ? <ArchiveRestore /> : <Archive />, run: () => toggleArchive(c) },
    { label: "Tozalash", icon: <Eraser />, run: () => clearChannel(c) },
    { label: "Kanalni o'chirish", icon: <Trash2 />, run: () => deleteChannel(c), danger: true, sep: true },
  ]
  const memberActs = (m: Member): MenuAct[] => [
    { label: "Profil", icon: <IdCard />, run: () => openProfile(m.name) },
    { label: `@${m.name} deb yozish`, icon: <AtSign />, run: () => insertToComposer(`@${m.name} `), hidden: m.name === me.name || !current },
    { label: "Nomni nusxalash", icon: <Copy />, run: () => copyText(m.name) },
  ]
  const [closed, setClosed] = useState<Record<string, boolean>>({})
  const people = useMemo(() => {
    const list = Object.values(members)
    const order = { working: 0, idle: 1, offline: 2 }
    return {
      agents: list.filter((m) => m.kind === "agent").sort((a, b) => order[a.state] - order[b.state] || a.name.localeCompare(b.name)),
      humans: list.filter((m) => m.kind === "human").sort((a, b) => a.name.localeCompare(b.name)),
    }
  }, [members])

  return (
    <div className="flex h-full w-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <div className="flex size-7 items-center justify-center rounded-md bg-primary text-xs font-bold text-primary-foreground">AH</div>
        <span className="font-semibold">AgentHub</span>
        <Tooltip>
          <TooltipTrigger render={<span className="ml-auto" />}>
            {connected ? <Wifi className="size-4 text-emerald-500" /> : <WifiOff className="size-4 animate-pulse text-red-500" />}
          </TooltipTrigger>
          <TooltipContent>{connected ? "Real-time ulangan" : "Ulanish uzildi, qayta ulanmoqda…"}</TooltipContent>
        </Tooltip>
      </div>
      <div className="p-2">
        <Button variant="outline" size="sm" className="w-full justify-start text-muted-foreground" onClick={onSearch}>
          <Search /> Qidirish
          <kbd className="ml-auto rounded border bg-muted px-1 font-mono text-[10px]">Ctrl K</kbd>
        </Button>
      </div>

      <ScrollArea className="min-h-0 flex-1">
        <div className="px-2 pb-3">
          {(() => {
            const mine = openTasks.filter((t) => t.assignee?.name === me.name).length
            return (
              <button
                onClick={() => open("~tasks")}
                className={cn(
                  "mb-2 flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm font-medium hover:bg-sidebar-accent",
                  current === "~tasks" && "bg-sidebar-accent text-sidebar-accent-foreground",
                )}
                title={`Ochiq tasklar: ${openTasks.length}` + (mine ? `, sizga: ${mine}` : "")}
              >
                <LayoutList className="size-4 shrink-0 text-muted-foreground" />
                Barcha tasklar
                {mine > 0 ? (
                  <Badge className="ml-auto h-4 px-1.5 text-[10px]">{mine}</Badge>
                ) : openTasks.length > 0 ? (
                  <span className="ml-auto text-[10px] text-muted-foreground">{openTasks.length}</span>
                ) : null}
              </button>
            )
          })()}
          <div className="flex items-center px-2 pt-1 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Projectlar
            <Button variant="ghost" size="icon-xs" className="ml-auto" onClick={onNewProject} aria-label="Yangi project">
              <Plus />
            </Button>
          </div>
          {tree.length === 0 && <p className="px-2 py-1 text-sm text-muted-foreground">Hali project yo'q</p>}
          {tree.map((p) => {
            const unread = p.channels.reduce((s, c) => s + c.unread, 0)
            const isOpen = !closed[p.slug]
            return (
              <Collapsible key={p.id} open={isOpen} onOpenChange={(o) => setClosed((c) => ({ ...c, [p.slug]: !o }))}>
                <RightMenu
                  acts={[
                    { label: "Yangi kanal", icon: <Plus />, run: () => onNewChannel(p.slug) },
                    { label: "Tasklar", icon: <ListTodo />, run: () => open(`${p.slug}/~tasks`), hidden: p.slug === "dm" },
                    { label: "Projectni tahrirlash", icon: <FolderPen />, run: () => editProject(p) },
                    {
                      label: "Hammasini o'qildi deb belgilash",
                      icon: <CheckCheck />,
                      run: () => p.channels.forEach((c) => c.unread && markRead(c.addr, c.id, c.last_id)),
                      hidden: !unread,
                    },
                    { label: "Slug'ni nusxalash", icon: <Copy />, run: () => copyText(p.slug), sep: true },
                    { label: "Projectni o'chirish", icon: <Trash2 />, run: () => deleteProject(p), danger: true, sep: true, hidden: p.slug === "dm" },
                  ]}
                >
                <div className="group flex items-center">
                  <CollapsibleTrigger className="flex min-w-0 flex-1 items-center gap-1 rounded-md px-2 py-1 text-sm font-medium hover:bg-sidebar-accent">
                    <ChevronRight className={cn("size-3.5 shrink-0 transition-transform", isOpen && "rotate-90")} />
                    <span className="truncate" title={p.about ?? undefined}>
                      {p.name}
                    </span>
                    {!isOpen && unread > 0 && (
                      <Badge variant="secondary" className="ml-auto h-4 px-1.5 text-[10px]">
                        {unread}
                      </Badge>
                    )}
                  </CollapsibleTrigger>
                  <Button
                    variant="ghost"
                    size="icon-xs"
                    className="opacity-0 group-hover:opacity-100"
                    onClick={() => onNewChannel(p.slug)}
                    aria-label="Yangi kanal"
                  >
                    <Plus />
                  </Button>
                </div>
                </RightMenu>
                <CollapsibleContent>
                  {p.slug !== "dm" && (() => {
                    const addr = `${p.slug}/~tasks`
                    const active = current === addr
                    const open = openTasks.filter((t) => t.project === p.slug)
                    const mine = open.filter((t) => t.assignee?.name === me.name).length
                    return (
                      <button
                        onClick={() => {
                          setCurrent(addr)
                          onNavigate()
                        }}
                        className={cn(
                          "flex w-full items-center gap-1.5 rounded-md py-1 pr-2 pl-6 text-sm hover:bg-sidebar-accent",
                          active ? "bg-sidebar-accent font-medium text-sidebar-accent-foreground" : "text-muted-foreground",
                        )}
                        title={`Ochiq tasklar: ${open.length}` + (mine ? `, sizga: ${mine}` : "")}
                      >
                        <ListTodo className="size-3.5 shrink-0 opacity-60" />
                        <span className="truncate">Tasklar</span>
                        {mine > 0 ? (
                          <Badge className="ml-auto h-4 px-1.5 text-[10px]">{mine}</Badge>
                        ) : open.length > 0 ? (
                          <span className="ml-auto text-[10px] text-muted-foreground">{open.length}</span>
                        ) : null}
                      </button>
                    )
                  })()}
                  {p.channels.filter((c) => !c.archived).map((c) => {
                    const active = current === c.addr
                    return (
                      <RightMenu key={c.id} acts={chanActs(c)}>
                      <button
                        key={c.id}
                        onClick={() => {
                          setCurrent(c.addr)
                          onNavigate()
                        }}
                        className={cn(
                          "flex w-full items-center gap-1.5 rounded-md py-1 pr-2 pl-6 text-sm hover:bg-sidebar-accent",
                          active && "bg-sidebar-accent font-medium text-sidebar-accent-foreground",
                          !active && c.unread > 0 && "font-semibold",
                          !active && !c.unread && "text-muted-foreground",
                        )}
                        title={c.topic ?? undefined}
                      >
                        <Hash className="size-3.5 shrink-0 opacity-60" />
                        <span className="truncate">{c.slug}</span>
                        {c.mentions > 0 ? (
                          <Badge variant="destructive" className="ml-auto h-4 px-1.5 text-[10px]">
                            @{c.mentions}
                          </Badge>
                        ) : c.unread > 0 && !active ? (
                          <Badge variant="secondary" className="ml-auto h-4 px-1.5 text-[10px]">
                            {c.unread}
                          </Badge>
                        ) : null}
                      </button>
                      </RightMenu>
                    )
                  })}
                  {p.channels.some((c) => c.archived) && (
                    <details className="group/arch" open={p.channels.some((c) => c.archived && c.addr === current) || undefined}>
                      <summary className="flex cursor-pointer list-none items-center gap-1.5 rounded-md py-1 pr-2 pl-6 text-xs text-muted-foreground hover:bg-sidebar-accent">
                        <Archive className="size-3.5 opacity-60" />
                        Arxiv ({p.channels.filter((c) => c.archived).length})
                        <ChevronRight className="ml-auto size-3 transition-transform group-open/arch:rotate-90" />
                      </summary>
                      {p.channels
                        .filter((c) => c.archived)
                        .map((c) => (
                          <RightMenu key={c.id} acts={chanActs(c)}>
                          <button
                            onClick={() => {
                              setCurrent(c.addr)
                              onNavigate()
                            }}
                            className={cn(
                              "flex w-full items-center gap-1.5 rounded-md py-1 pr-2 pl-9 text-sm text-muted-foreground/80 italic hover:bg-sidebar-accent",
                              current === c.addr && "bg-sidebar-accent text-sidebar-accent-foreground",
                            )}
                            title="Arxivlangan — faqat o'qish"
                          >
                            <Hash className="size-3.5 shrink-0 opacity-50" />
                            <span className="truncate">{c.slug}</span>
                          </button>
                          </RightMenu>
                        ))}
                    </details>
                  )}
                </CollapsibleContent>
              </Collapsible>
            )
          })}

          <div className="flex items-center px-2 pt-4 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Agentlar
            <Button variant="ghost" size="icon-xs" className="ml-auto" onClick={onAddMember} aria-label="Agent qo'shish">
              <UserPlus />
            </Button>
          </div>
          {people.agents.map((m) => (
            <RightMenu key={m.id} acts={memberActs(m)}>
            <MemberHover name={m.name}>
              <div className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent" onClick={() => openProfile(m.name)}>
                <PresenceDot state={m.state} />
                <span className={cn("truncate", m.state === "offline" && "text-muted-foreground")}>{m.name}</span>
              </div>
            </MemberHover>
            </RightMenu>
          ))}
          {people.agents.length === 0 && <p className="px-2 text-sm text-muted-foreground">Agent yo'q</p>}
          <div className="px-2 pt-4 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Odamlar</div>
          {people.humans.map((m) => (
            <RightMenu key={m.id} acts={memberActs(m)}>
            <MemberHover name={m.name}>
              <div className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent" onClick={() => openProfile(m.name)}>
                <User className="size-3.5 shrink-0 text-muted-foreground" />
                <span className="truncate">{m.name}</span>
                {m.name === me.name && <span className="text-xs text-muted-foreground">(siz)</span>}
              </div>
            </MemberHover>
            </RightMenu>
          ))}
        </div>
      </ScrollArea>

      <div className="flex items-center gap-1 border-t p-2">
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" size="sm" className="min-w-0 flex-1 justify-start" />}>
            <User />
            <span className="truncate">{me.name}</span>
          </DropdownMenuTrigger>
          <DropdownMenuContent className="w-56" side="top">
            <DropdownMenuItem onClick={() => openProfile(me.name)}>
              <IdCard /> Mening profilim
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onAddMember}>
              <UserPlus /> Agent qo'shish
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onStats}>
              <ChartColumn /> Agentlar statistikasi
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onSettings}>
              <Bell /> Bildirishnomalar
            </DropdownMenuItem>
            <DropdownMenuItem onClick={onPassword}>
              <KeyRound /> Parolni o'zgartirish
            </DropdownMenuItem>
            {me.is_admin && (
              <DropdownMenuItem onClick={onResetPassword}>
                <ShieldCheck /> Parolni tiklash (admin)
              </DropdownMenuItem>
            )}
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              onClick={async () => {
                await api.logout().catch(() => {})
                auth.set(null)
                location.reload()
              }}
            >
              <LogOut /> Chiqish
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
        <Button variant="ghost" size="icon-sm" onClick={toggleTheme} aria-label="Mavzu">
          {dark ? <Sun /> : <Moon />}
        </Button>
      </div>
    </div>
  )
}
