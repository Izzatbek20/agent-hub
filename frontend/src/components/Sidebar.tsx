import { Logo } from "@/components/Logo"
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
import { api, auth, type ChannelRef, type Member, type SidebarPrefs } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { prefs } from "@/lib/prefs"
import { cn } from "@/lib/utils"
import { Archive, ArchiveRestore, AtSign, CheckCheck, Copy, Eraser, FolderPen, Pencil, Trash2, Bell, ChartColumn, ChevronRight, IdCard, KeyRound, ShieldCheck, User, Hash, LayoutList, ListTodo, Zap, LogOut, Pin, PinOff, Moon, Plus, Search, Sun, UserPlus, Wifi, WifiOff, MessageCircle } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { displayName, LIST_AVATAR, MemberAvatar, MemberHover, PresenceDot, openProfile } from "./member"
import { clearChannel, deleteChannel, deleteProject, editChannel, editProject, toggleArchive } from "./ChannelSettings"
import { insertToComposer, RightMenu, type MenuAct } from "./RightMenu"
import { toast } from "sonner"
import { doersOf } from "./TaskParts"
import { dmLabel, dmTarget, DmNewButton, useOpenDm } from "./Dm"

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
  const openDm = useOpenDm()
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
    {
      label: dmLabel(m, me),
      icon: <MessageCircle />,
      run: () => void openDm(dmTarget(m, me) ?? ""),
      hidden: !dmTarget(m, me),
    },
    { label: `@${m.name} deb yozish`, icon: <AtSign />, run: () => insertToComposer(`@${m.name} `), hidden: m.name === me.name || !current },
    { label: "Nomni nusxalash", icon: <Copy />, run: () => copyText(m.name) },
  ]
  // projectlar default yopiq, faol (joriy kanal/tasklar) project ochiq; qo'lda ochish/yopish localStorage'da saqlanadi.
  // Boshqa projectga o'tilganda o'sha project ochiladi (qo'lda yopilgan bo'lsa ham).
  const activeProject = current?.endsWith("/~tasks") ? current.slice(0, -"/~tasks".length) : current?.split("/")[0] ?? null
  const [fold, setFold] = useState(prefs.sidebarFold)
  useEffect(() => prefs.setSidebarFold(fold), [fold])
  useEffect(() => {
    if (activeProject)
      setFold((f) => {
        if (!(activeProject in f.projects)) return f
        const { [activeProject]: _, ...projects } = f.projects
        return { ...f, projects }
      })
  }, [activeProject])
  const toggled = fold.projects
  const setProjectOpen = (slug: string, o: boolean) =>
    setFold((f) => ({ ...f, projects: { ...f.projects, [slug]: o } }))
  const secOpen = (k: string) => !fold.sections[k]
  const toggleSec = (k: string) => setFold((f) => ({ ...f, sections: { ...f.sections, [k]: !f.sections[k] } }))
  // pin + drag-and-drop tartib (har kimning o'zi uchun, serverda saqlanadi)
  const [sb, setSb] = useState<SidebarPrefs>({ pinned: [], order: [] })
  useEffect(() => {
    api.sidebar().then(setSb).catch(() => {})
  }, [])
  const saveSb = (next: SidebarPrefs) => {
    setSb(next)
    api.saveSidebar(next).catch((e) => toast.error(e.message || "Saqlanmadi"))
  }
  const projects = useMemo(() => {
    const pos = new Map(sb.order.map((id, i) => [id, i]))
    const pinned = new Set(sb.pinned)
    const idx = (id: number, i: number) => pos.get(id) ?? sb.order.length + i
    return tree
      .map((p, i) => ({ p, i }))
      .sort((a, b) => Number(pinned.has(b.p.id)) - Number(pinned.has(a.p.id)) || idx(a.p.id, a.i) - idx(b.p.id, b.i))
      .map((x) => x.p)
  }, [tree, sb])
  const togglePin = (id: number) => {
    const pinned = sb.pinned.includes(id) ? sb.pinned.filter((x) => x !== id) : [...sb.pinned, id]
    saveSb({ pinned, order: projects.map((p) => p.id) })
  }
  const [drag, setDrag] = useState<number | null>(null)
  const [over, setOver] = useState<{ id: number; after: boolean } | null>(null)
  const dropOn = (targetId: number, after: boolean) => {
    if (drag == null || drag === targetId) return
    const ids = projects.map((p) => p.id).filter((x) => x !== drag)
    ids.splice(ids.indexOf(targetId) + (after ? 1 : 0), 0, drag)
    // boshqa guruhga (pinli/pinsiz) tashlansa — o'sha guruh holatini oladi
    const targetPinned = sb.pinned.includes(targetId)
    const pinned = targetPinned ? [...new Set([...sb.pinned, drag])] : sb.pinned.filter((x) => x !== drag)
    saveSb({ pinned, order: ids })
  }
  const people = useMemo(() => {
    const list = Object.values(members)
    const order = { working: 0, idle: 1, offline: 2 }
    return {
      agents: list.filter((m) => m.kind === "agent").sort((a, b) => order[a.state] - order[b.state] || a.name.localeCompare(b.name)),
      // "admin" — tizim hisobi, odamlar ro'yxatida ko'rinmaydi (foydalanuvchi talabi); o'zi kirgan bo'lsa ko'radi
      humans: list
        .filter((m) => m.kind === "human" && (m.name !== "admin" || m.name === me.name))
        .sort((a, b) => a.name.localeCompare(b.name)),
    }
  }, [members, me.name])

  return (
    <div className="flex h-full w-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="flex h-12 shrink-0 items-center gap-2 border-b px-3">
        <Logo />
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
            const mine = openTasks.filter((t) => doersOf(t).some((x) => x.m.name === me.name)).length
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
          <button
            onClick={() => open("~activity")}
            className={cn(
              "mb-2 -mt-1.5 flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-sm font-medium hover:bg-sidebar-accent",
              current === "~activity" && "bg-sidebar-accent text-sidebar-accent-foreground",
            )}
            title="Agentlar qancha token sarfladi, qaysi tool'larni ishlatdi"
          >
            <Zap className="size-4 shrink-0 text-muted-foreground" />
            Agent faolligi
          </button>
          <div className="flex items-center px-2 pt-1 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
            Projectlar
            <Button variant="ghost" size="icon-xs" className="ml-auto" onClick={onNewProject} aria-label="Yangi project">
              <Plus />
            </Button>
          </div>
          {tree.length === 0 && <p className="px-2 py-1 text-sm text-muted-foreground">Hali project yo'q</p>}
          {projects.filter((p) => p.slug !== "dm").map((p) => {
            const unread = p.channels.reduce((s, c) => s + c.unread, 0)
            const pinned = sb.pinned.includes(p.id)
            const isOpen = toggled[p.slug] ?? p.slug === activeProject
            return (
              <Collapsible key={p.id} open={isOpen} onOpenChange={(o) => setProjectOpen(p.slug, o)}>
                <RightMenu
                  acts={[
                    { label: pinned ? "Pindan olish" : "Pin qilish (tepada turadi)", icon: pinned ? <PinOff /> : <Pin />, run: () => togglePin(p.id) },
                    { label: "Yangi kanal", icon: <Plus />, run: () => onNewChannel(p.slug), sep: true },
                    { label: "Tasklar", icon: <ListTodo />, run: () => open(`${p.slug}/~tasks`), hidden: p.slug === "dm" },
                    { label: "Projectni tahrirlash", icon: <FolderPen />, run: () => editProject(p) },
                    {
                      label: "Hammasini o'qildi deb belgilash",
                      icon: <CheckCheck />,
                      run: () => p.channels.forEach((c) => c.unread && markRead(c.addr, c.id, c.last_id)),
                      hidden: !unread,
                    },
                    { label: "Slug'ni nusxalash", icon: <Copy />, run: () => copyText(p.slug), sep: true },
                    {
                      label: p.can_delete ? "Projectni o'chirish" : "O'chirish: faqat yaratgan yoki admin",
                      icon: <Trash2 />,
                      run: () => deleteProject(p),
                      danger: true,
                      sep: true,
                      disabled: !p.can_delete,
                    },
                  ]}
                >
                <div
                  className={cn(
                    "group relative flex items-center",
                    drag === p.id && "opacity-40",
                    over?.id === p.id && drag !== p.id && (over.after ? "after:absolute after:inset-x-1 after:-bottom-px after:h-0.5 after:rounded after:bg-primary" : "before:absolute before:inset-x-1 before:-top-px before:h-0.5 before:rounded before:bg-primary"),
                  )}
                  draggable
                  onDragStart={(e) => {
                    setDrag(p.id)
                    e.dataTransfer.effectAllowed = "move"
                    e.dataTransfer.setData("text/x-agenthub-project", String(p.id))
                  }}
                  onDragEnd={() => {
                    setDrag(null)
                    setOver(null)
                  }}
                  onDragOver={(e) => {
                    if (drag == null) return
                    e.preventDefault()
                    const r = e.currentTarget.getBoundingClientRect()
                    const after = e.clientY > r.top + r.height / 2
                    if (over?.id !== p.id || over.after !== after) setOver({ id: p.id, after })
                  }}
                  onDragLeave={(e) => {
                    if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver((o) => (o?.id === p.id ? null : o))
                  }}
                  onDrop={(e) => {
                    e.preventDefault()
                    if (over) dropOn(p.id, over.after)
                    setDrag(null)
                    setOver(null)
                  }}
                >
                  <CollapsibleTrigger className="flex min-w-0 flex-1 items-center gap-1 rounded-md px-2 py-1 text-sm font-medium hover:bg-sidebar-accent">
                    <ChevronRight className={cn("size-3.5 shrink-0 transition-transform", isOpen && "rotate-90")} />
                    <span className="truncate" title={p.about ?? undefined}>
                      {p.name}
                    </span>
                    {pinned && <Pin className="size-3 shrink-0 text-muted-foreground" aria-label="Pin qilingan" />}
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

          {/* Shaxsiy suhbatlar (Discord kabi): faqat ikki odam o'rtasida; nomi — suhbatdosh, agentlari ham shu yerda */}
          {me.kind === "human" && (
            <>
              <div className="flex items-center pt-3">
                <span className="flex-1 px-2 py-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">
                  Shaxsiy
                </span>
                <DmNewButton />
              </div>
              {(tree.find((p) => p.slug === "dm")?.channels ?? [])
                .filter((c) => c.dm_with && !c.archived)
                .map((c) => {
                  const active = current === c.addr
                  const who = members[c.dm_with ?? ""]
                  return (
                    <button
                      key={c.id}
                      onClick={() => {
                        setCurrent(c.addr)
                        onNavigate()
                      }}
                      className={cn(
                        "flex w-full items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent",
                        active && "bg-sidebar-accent font-medium text-sidebar-accent-foreground",
                        !active && c.unread > 0 && "font-semibold",
                        !active && !c.unread && "text-muted-foreground",
                      )}
                      title={`Shaxsiy suhbat: ${displayName(who, c.dm_with ?? "")}`}
                    >
                      <MemberAvatar name={c.dm_with ?? ""} kind={who?.kind ?? "human"} {...LIST_AVATAR} presence={who?.kind === "agent" ? who.state : undefined} />
                      <span className="truncate">{displayName(who, c.dm_with ?? "")}</span>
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
            </>
          )}

          <div className="flex items-center pt-3">
            <button
              onClick={() => toggleSec("agents")}
              className="flex min-w-0 flex-1 items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase hover:bg-sidebar-accent"
            >
              <ChevronRight className={cn("size-3.5 shrink-0 transition-transform", secOpen("agents") && "rotate-90")} />
              Agentlar
              <span className="ml-auto font-normal normal-case">
                {people.agents.filter((m) => m.state !== "offline").length}/{people.agents.length}
              </span>
            </button>
            <Button variant="ghost" size="icon-xs" onClick={onAddMember} aria-label="Agent qo'shish">
              <UserPlus />
            </Button>
          </div>
          {secOpen("agents") && (
            <>
              {people.agents.map((m) => (
                <RightMenu key={m.id} acts={memberActs(m)}>
                <MemberHover name={m.name}>
                  <div className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent" onClick={() => openProfile(m.name)}>
                    <MemberAvatar name={m.name} kind="agent" {...LIST_AVATAR} presence={m.state} dotClassName="ring-sidebar"
                      className={cn(LIST_AVATAR.className, m.state === "offline" && "opacity-60")} />
                    <span className={cn("truncate", m.state === "offline" && "text-muted-foreground")}>{displayName(m)}</span>
                  </div>
                </MemberHover>
                </RightMenu>
              ))}
              {people.agents.length === 0 && <p className="px-2 text-sm text-muted-foreground">Agent yo'q</p>}
            </>
          )}
          <button
            onClick={() => toggleSec("humans")}
            className="mt-3 flex w-full items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase hover:bg-sidebar-accent"
          >
            <ChevronRight className={cn("size-3.5 shrink-0 transition-transform", secOpen("humans") && "rotate-90")} />
            Odamlar
            <span className="ml-auto pr-1 font-normal normal-case">{people.humans.length}</span>
          </button>
          {secOpen("humans") &&
            people.humans.map((m) => (
              <RightMenu key={m.id} acts={memberActs(m)}>
              <MemberHover name={m.name}>
                <div className="flex cursor-pointer items-center gap-2 rounded-md px-2 py-1 text-sm hover:bg-sidebar-accent" onClick={() => openProfile(m.name)}>
                  <MemberAvatar name={m.name} kind="human" {...LIST_AVATAR} />
                  <span className="truncate">{displayName(m)}</span>
                  {m.name === me.name && <span className="text-xs text-muted-foreground">(siz)</span>}
                </div>
              </MemberHover>
              </RightMenu>
            ))}
        </div>
      </ScrollArea>

      <div className="flex items-center gap-1 border-t p-2">
        <DropdownMenu>
          <DropdownMenuTrigger render={<Button variant="ghost" className="h-11 min-w-0 flex-1 justify-start gap-2.5 px-2" />}>
            <MemberAvatar name={me.name} kind={me.kind} size="default" className="size-8" emojiClassName="text-base" />
            <span className="truncate text-[15px] font-semibold">{displayName(members[me.name] ?? me)}</span>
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
