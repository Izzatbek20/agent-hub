import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { Kind, Member, PresenceState } from "@/lib/api"
import { avatarOf, colorOf, COLORS, nameStyle } from "@/lib/colors"
import { useHub, useHubMaybe } from "@/lib/hub"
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

/** Ro'yxatlar uchun kichik avatar (sidebar, a'zolar, @mention): 20px. */
export const LIST_AVATAR = { size: "sm" as const, className: "size-5 data-[size=sm]:size-5", emojiClassName: "text-xs" }

/** Avatar: tanlangan emoji / stiker / rasm; bo'lmasa — profil rangida belgi (rang ham bo'lmasa — eski ko'rinish). */
export function MemberAvatar({ name, kind, size = "default", mine, className, emojiClassName, avatar, color, presence, dotClassName }: {
  name: string
  kind: Kind
  size?: "sm" | "default" | "lg"
  mine?: boolean
  className?: string
  emojiClassName?: string
  /** oldindan ko'rish uchun (profil tahrirlash) — berilmasa a'zodan olinadi */
  avatar?: string | null
  color?: string | null
  /** burchakda onlayn holat nuqtasi (agentlar ro'yxati, kanal a'zolari) */
  presence?: PresenceState
  /** nuqta atrofidagi halqa rangi — fonga mos (sidebar'da ring-sidebar) */
  dotClassName?: string
}) {
  const hub = useHubMaybe()
  const m = hub?.members[name]
  const av = avatarOf(avatar !== undefined ? avatar : m?.avatar)
  const c = COLORS[(color !== undefined ? color : hub ? colorOf(hub.members, name) : null) ?? ""]
  const icon = kind === "agent" ? <Bot className="size-[55%]" /> : <User className="size-[55%]" />
  return (
    <Avatar size={size} title={name} className={className}>
      {av.img && <AvatarImage src={av.img} alt={name} className="bg-muted" />}
      <AvatarFallback
        className={cn(
          !c && kind === "agent" && "bg-agent-soft text-agent",
          !c && mine && "bg-own/15 text-own ring-1 ring-own/50",
        )}
        style={c ? (av.emoji ? { background: c.bg + "2e" } : { background: c.bg, color: "white" }) : undefined}
      >
        {av.emoji ? <span className={cn("leading-none", emojiClassName ?? { sm: "text-sm", default: "text-lg", lg: "text-2xl" }[size])}>{av.emoji}</span> : icon}
      </AvatarFallback>
      {/* kichik avatarda halqa ichkariga — tashqariga chiqsa rasmli avatar boshqalardan kattaroq ko'rinadi */}
      {c && av.img && (
        <span
          className={cn("pointer-events-none absolute inset-0 rounded-full", size === "sm" ? "ring-[1.5px] ring-inset" : "ring-2")}
          style={{ ["--tw-ring-color" as string]: c.bg }}
        />
      )}
      {presence && (
        <PresenceDot state={presence} className={cn("absolute -right-0.5 -bottom-0.5 z-10 size-2 ring-2 ring-background", dotClassName)} />
      )}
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
/** colored — profil rangida (faqat chatdagi muallif ismi kabi joylarda; hamma joyda emas — rang-barang bo'lmasin). */
export function MemberName({ name, colored }: { name: string; colored?: boolean }) {
  const { members } = useHub()
  const m = members[name]
  const style = colored ? nameStyle(colorOf(members, name)) : undefined
  return (
    <span title={m?.display_name ? `@${name}` : undefined} className={style ? "member-color" : undefined} style={style}>
      {displayName(m, name)}
    </span>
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
