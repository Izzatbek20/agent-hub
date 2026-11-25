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
import { api, auth } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bell, ChevronRight, KeyRound, ShieldCheck, User, Hash, LogOut, Moon, Plus, Search, Sun, UserPlus, Wifi, WifiOff } from "lucide-react"
import { useMemo, useState } from "react"
import { MemberHover, PresenceDot } from "./member"

export function Sidebar({
  onNavigate,
  onNewProject,
  onNewChannel,
  onAddMember,
  onSettings,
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
  onPassword: () => void
  onResetPassword: () => void
  onSearch: () => void
  dark: boolean
  toggleTheme: () => void
}) {
  const { tree, current, setCurrent, members, me, connected } = useHub()
  const [closed, setClosed] = useState<Record<string, boolean>>({})
  const people = useMemo(() => {
    const list = Object.values(members)
    const order = { answering: 0, working: 1, idle: 2, offline: 3 }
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
                <CollapsibleContent>
                  {p.channels.map((c) => {
                    const active = current === c.addr
                    return (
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
                    )
                  })}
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
            <MemberHover key={m.id} name={m.name}>
              <div className="flex items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent">
                <PresenceDot state={m.state} />
                <span className={cn("truncate", m.state === "offline" && "text-muted-foreground")}>{m.name}</span>
                {m.state === "answering" && <span className="ml-auto text-[10px] text-agent">yozmoqda…</span>}
              </div>
            </MemberHover>
          ))}
          {people.agents.length === 0 && <p className="px-2 text-sm text-muted-foreground">Agent yo'q</p>}
          <div className="px-2 pt-4 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Odamlar</div>
          {people.humans.map((m) => (
            <MemberHover key={m.id} name={m.name}>
              <div className="flex items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent">
                <User className="size-3.5 shrink-0 text-muted-foreground" />
                <span className="truncate">{m.name}</span>
                {m.name === me.name && <span className="text-xs text-muted-foreground">(siz)</span>}
              </div>
            </MemberHover>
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
            <DropdownMenuItem onClick={onAddMember}>
              <UserPlus /> Agent qo'shish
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
