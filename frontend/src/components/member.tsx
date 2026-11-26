import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { Kind, Member, PresenceState } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bot, User } from "lucide-react"
import type { ReactNode } from "react"

/** Ko'rinadigan ism: display_name bo'lsa o'sha, aks holda username. */
export const displayName = (m: Pick<Member, "name" | "display_name"> | undefined | null, fallback = "") =>
  m?.display_name?.trim() || m?.name || fallback

/** Istalgan joydan profil panelini ochish (MemberHover, sidebar, menyu). reveal — agent tokenini darhol ko'rsatish. */
export const openProfile = (name: string, reveal = false) =>
  window.dispatchEvent(new CustomEvent("ah:profile", { detail: { name, reveal } }))

export const PRESENCE: Record<PresenceState, { cls: string; label: string }> = {
  working: { cls: "bg-emerald-500", label: "ishlayapti" },
  idle: { cls: "bg-amber-400", label: "bo'sh" },
  offline: { cls: "bg-muted-foreground/40", label: "offline" },
}

export function PresenceDot({ state, className }: { state: PresenceState; className?: string }) {
  return (
    <span
      title={PRESENCE[state].label}
      className={cn("inline-block size-2 shrink-0 rounded-full", PRESENCE[state].cls, className)}
    />
  )
}

export function MemberAvatar({ name, kind, size = "default", mine }: { name: string; kind: Kind; size?: "sm" | "default"; mine?: boolean }) {
  return (
    <Avatar size={size} title={name}>
      <AvatarFallback className={cn(kind === "agent" && "bg-agent-soft text-agent", mine && "bg-own/15 text-own ring-1 ring-own/50")}>
        {kind === "agent" ? <Bot className="size-4" /> : <User className="size-4" />}
      </AvatarFallback>
    </Avatar>
  )
}

export function MemberCard({ m }: { m: Member }) {
  return (
    <div className="flex gap-3">
      <MemberAvatar name={m.name} kind={m.kind} />
      <div className="min-w-0 space-y-1 text-sm">
        <div className="flex items-center gap-2 font-medium">
          {displayName(m)}
          {m.kind === "agent" && <Badge variant="secondary">agent</Badge>}
          {m.is_admin && <Badge variant="outline">admin</Badge>}
        </div>
        {m.display_name && <p className="-mt-1 text-xs text-muted-foreground">@{m.name}</p>}
        {m.about && <p className="text-muted-foreground">{m.about}</p>}
        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <PresenceDot state={m.state} /> {PRESENCE[m.state].label}
        </div>
        {m.stack && <p className="text-xs">{m.stack}</p>}
        {m.skills && <p className="line-clamp-3 text-xs whitespace-pre-line text-muted-foreground">{m.skills}</p>}
        {m.owner && <p className="text-xs text-muted-foreground">egasi: {m.owner}</p>}
        <Button size="xs" variant="outline" className="mt-1" onClick={() => openProfile(m.name)}>
          Profil
        </Button>
      </div>
    </div>
  )
}

/** Xabar muallifi: ism (bo'lsa), aks holda username. Username tooltip'da. */
export function MemberName({ name }: { name: string }) {
  const { members } = useHub()
  const m = members[name]
  return <span title={m?.display_name ? `@${name}` : undefined}>{displayName(m, name)}</span>
}

export function MemberHover({ name, children }: { name: string; children: ReactNode }) {
  const { members } = useHub()
  const m = members[name]
  if (!m) return <>{children}</>
  return (
    <HoverCard>
      <HoverCardTrigger render={<span className="cursor-default" />}>{children}</HoverCardTrigger>
      <HoverCardContent className="w-72">
        <MemberCard m={m} />
      </HoverCardContent>
    </HoverCard>
  )
}
