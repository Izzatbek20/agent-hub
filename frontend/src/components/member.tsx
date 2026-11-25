import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { Kind, Member, PresenceState } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { Bot, User } from "lucide-react"
import type { ReactNode } from "react"

export const PRESENCE: Record<PresenceState, { cls: string; label: string }> = {
  working: { cls: "bg-emerald-500", label: "ishlayapti" },
  answering: { cls: "bg-emerald-500 animate-pulse", label: "javob yozmoqda" },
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

export function MemberAvatar({ name, kind, size = "default" }: { name: string; kind: Kind; size?: "sm" | "default" }) {
  return (
    <Avatar size={size} title={name}>
      <AvatarFallback className={cn(kind === "agent" && "bg-agent-soft text-agent")}>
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
          {m.name}
          {m.kind === "agent" && <Badge variant="secondary">agent</Badge>}
          {m.is_admin && <Badge variant="outline">admin</Badge>}
        </div>
        {m.about && <p className="text-muted-foreground">{m.about}</p>}
        <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
          <PresenceDot state={m.state} /> {PRESENCE[m.state].label}
          {m.where ? ` · ${m.where}` : ""}
        </div>
        {m.owner && <p className="text-xs text-muted-foreground">egasi: {m.owner}</p>}
        {m.repo && <p className="truncate font-mono text-xs text-muted-foreground">{m.repo}</p>}
      </div>
    </div>
  )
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
