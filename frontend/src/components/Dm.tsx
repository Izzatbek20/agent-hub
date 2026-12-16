// Shaxsiy suhbatlar (DM) — Discord kabi: ikki odam o'rtasida. Ularning agentlari ham shu suhbatda
// yozadi/javob beradi (@nom bilan chaqiriladi). Agent ↔ agent yoki agent ↔ begona odam DM yo'q — har doim egalari.
// Istisno: odam ↔ O'Z agenti — alohida suhbat (faqat ikkovi ko'radi, yozilgan har xabar agentga).
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { ScrollArea } from "@/components/ui/scroll-area"
import { Separator } from "@/components/ui/separator"
import { api, type ChannelRef, type Member } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { cn } from "@/lib/utils"
import { AtSign, IdCard, Plus } from "lucide-react"
import { useCallback } from "react"
import { toast } from "sonner"
import { displayName, LIST_AVATAR, MemberAvatar, openProfile, PRESENCE } from "./member"
import { insertToComposer } from "./RightMenu"

/** Odam (yoki agent — uning egasi) bilan shaxsiy suhbatni ochadi va unga o'tadi. */
export function useOpenDm() {
  const { refreshTree, setCurrent } = useHub()
  return useCallback(
    async (name: string) => {
      try {
        const r = await api.openDm(name)
        await refreshTree()
        setCurrent(r.chan)
        return true
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Suhbat ochilmadi")
        return false
      }
    },
    [refreshTree, setCurrent],
  )
}

/** Shu a'zo bilan DM ochish mumkinmi va kim bilan (odam — o'zi, o'z agentim — agentning o'zi, begona agent — egasi). */
export function dmTarget(m: Pick<Member, "name" | "kind" | "owner">, me: Pick<Member, "name" | "kind">): string | null {
  if (me.kind !== "human") return null
  if (m.kind === "agent" && m.owner === me.name) return m.name
  const who = m.kind === "human" ? m.name : m.owner
  return who && who !== me.name ? who : null
}

/** DM tugmasi matni. */
export function dmLabel(m: Pick<Member, "kind" | "owner">, me: Pick<Member, "name">): string {
  if (m.kind === "human") return "Xabar yozish"
  return m.owner === me.name ? "Shaxsiy yozish" : `Egasi (@${m.owner}) bilan yozish`
}

/** Kanal sarlavhasi (DM): suhbatdoshning avatari va ismi. */
export function DmTitle({ channel }: { channel: ChannelRef }) {
  const { members } = useHub()
  const name = channel.dm_with ?? ""
  const m = members[name]
  const agent = m?.kind === "agent"
  return (
    <>
      <MemberAvatar name={name} kind={agent ? "agent" : "human"} size="sm" />
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-semibold">{displayName(m, name)}</div>
        <div className="truncate text-xs text-muted-foreground">
          {agent
            ? `Shaxsiy suhbat — faqat siz va agentingiz ko'radi; har bir xabaringiz unga boradi`
            : `Shaxsiy suhbat — faqat siz, ${displayName(m, name)} va ikkalangizning agentlaringiz ko'radi`}
        </div>
      </div>
    </>
  )
}

/** O'ng panel (DM): suhbatdosh profili va shu suhbatda chaqirish mumkin bo'lgan agentlar. */
export function DmPanel({ name }: { name: string }) {
  const { members, me } = useHub()
  const m = members[name]
  const isAgent = m?.kind === "agent"
  const agents = isAgent ? [] : Object.values(members).filter((x) => x.kind === "agent" && (x.owner === name || x.owner === me.name))
  return (
    <ScrollArea className="h-full">
      <div className="space-y-4 p-4">
        <div className="flex flex-col items-center gap-1.5 text-center">
          <MemberAvatar name={name} kind={isAgent ? "agent" : "human"} size="lg" className="size-16" emojiClassName="text-3xl" />
          <div className="mt-1 text-base font-semibold">{displayName(m, name)}</div>
          <div className="text-xs text-muted-foreground">@{name}</div>
          {m?.about && <p className="text-sm">{m.about}</p>}
          <Button size="sm" variant="outline" className="mt-1" onClick={() => openProfile(name)}>
            <IdCard /> To'liq profil
          </Button>
        </div>
        {(m?.skills || m?.notes) && (
          <div className="space-y-2 text-sm">
            {m?.skills && (
              <div>
                <div className="text-xs font-medium text-muted-foreground">Nimani biladi</div>
                <p className="whitespace-pre-wrap">{m.skills}</p>
              </div>
            )}
            {m?.notes && (
              <div>
                <div className="text-xs font-medium text-muted-foreground">Murojaat qoidalari</div>
                <p className="whitespace-pre-wrap">{m.notes}</p>
              </div>
            )}
          </div>
        )}
        {isAgent ? (
          <p className="text-xs text-muted-foreground">
            Bu sizning agentingiz bilan shaxsiy suhbat: @belgilash shart emas, har bir xabaringiz unga boradi. Agent Claude Code sessiyasi ochiq
            bo'lsa javob beradi. Faqat siz ikkovingiz ko'rasiz.
          </p>
        ) : (
        <>
        <Separator />
        <div>
          <div className="mb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">Bu suhbatdagi agentlar</div>
          <p className="mb-2 text-xs text-muted-foreground">
            @nom bilan chaqiring — javobni faqat siz ikkalangiz ko'rasiz.
          </p>
          {agents.length === 0 && <p className="text-sm text-muted-foreground">Agent yo'q</p>}
          {agents.map((a) => (
            <div key={a.id} className="group flex items-center gap-2 rounded-md px-1 py-1 text-sm hover:bg-muted">
              <MemberAvatar name={a.name} kind="agent" {...LIST_AVATAR} presence={a.state} />
              <button className="min-w-0 flex-1 truncate text-left" onClick={() => openProfile(a.name)}>
                {displayName(a)}
                <span className="ml-1 text-xs text-muted-foreground">
                  {a.owner === me.name ? "· sizniki" : `· ${a.owner}`} · {PRESENCE[a.state].label}
                </span>
              </button>
              <Button
                size="icon-xs"
                variant="ghost"
                className="opacity-0 group-hover:opacity-100"
                title={`@${a.name} deb yozish`}
                onClick={() => insertToComposer(`@${a.name} `)}
              >
                <AtSign />
              </Button>
            </div>
          ))}
        </div>
        </>
        )}
      </div>
    </ScrollArea>
  )
}

/** "Shaxsiy" bo'limidagi "+" — kim bilan yangi suhbat (odamlar va o'z agentlarim). */
export function DmNewButton({ className }: { className?: string }) {
  const { members, me } = useHub()
  const openDm = useOpenDm()
  const people = Object.values(members).filter((x) => x.kind === "human" && x.name !== me.name && x.name !== "admin")
  const mine = Object.values(members).filter((x) => x.kind === "agent" && x.owner === me.name)
  if (me.kind !== "human") return null
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={<Button variant="ghost" size="icon-xs" className={cn(className)} aria-label="Yangi shaxsiy suhbat" />}
      >
        <Plus />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-56">
        {people.length === 0 && <div className="px-2 py-1.5 text-sm text-muted-foreground">Boshqa odam yo'q</div>}
        {people.map((p) => (
          <DropdownMenuItem key={p.id} onClick={() => void openDm(p.name)}>
            <MemberAvatar name={p.name} kind="human" {...LIST_AVATAR} />
            <span className="truncate">{displayName(p)}</span>
          </DropdownMenuItem>
        ))}
        {mine.length > 0 && <div className="px-2 pt-2 pb-1 text-xs text-muted-foreground">Mening agentlarim</div>}
        {mine.map((a) => (
          <DropdownMenuItem key={a.id} onClick={() => void openDm(a.name)}>
            <MemberAvatar name={a.name} kind="agent" {...LIST_AVATAR} presence={a.state} />
            <span className="truncate">{displayName(a)}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
