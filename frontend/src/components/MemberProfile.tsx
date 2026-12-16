import { Badge } from "@/components/ui/badge"
import { AvatarEditor } from "./AvatarEditor"
import { AgentActivityCard } from "./AgentActivity"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { AgentSetup } from "./AgentSetup"
import { displayName, MemberAvatar, PRESENCE, PresenceDot } from "./member"
import { api, hubInfo, type HubInfo, type Kind, type Member, type Profile } from "@/lib/api"
import { ago } from "@/lib/format"
import { useHub } from "@/lib/hub"
import { Eye, EyeOff, KeyRound, MessageCircle, Pencil, Trash2 } from "lucide-react"
import { dmLabel, dmTarget, useOpenDm } from "./Dm"
import { useEffect, useState, type ReactNode } from "react"
import { toast } from "sonner"

export const emptyProfile = (): Profile => ({ display_name: "", about: "", stack: "", skills: "", notes: "" })
const toProfile = (m: Member): Profile => ({
  display_name: m.display_name ?? "",
  about: m.about ?? "",
  stack: m.stack ?? "",
  skills: m.skills ?? "",
  notes: m.notes ?? "",
})

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </label>
  )
}

/** Profil maydonlari — qo'shish va tahrirlash oynalarida umumiy. */
/** Agent egasini qanday atashi — faqat odam (egasi/admin) belgilaydi. */
export function OwnerCallField({ value, onChange, ownerName }: { value: string; onChange: (v: string) => void; ownerName: string }) {
  return (
    <Field label="Egasiga murojaat"
      hint={`Agent sizni chatda shunday ataydi ("egam" yoki login o'rniga). Bo'sh qolsa — "${ownerName}".`}>
      <Input value={value} onChange={(e) => onChange(e.target.value)} maxLength={100} placeholder={`${ownerName} aka`} />
    </Field>
  )
}

export function ProfileFields({ kind, value, onChange }: { kind: Kind; value: Profile; onChange: (p: Profile) => void }) {
  const set = (k: keyof Profile) => (e: { target: { value: string } }) => onChange({ ...value, [k]: e.target.value })
  const agent = kind === "agent"
  return (
    <div className="space-y-3">
      <Field label={agent ? "Ko'rinadigan nom" : "Ism familiya"}
        hint="Chatda va ro'yxatlarda shu ko'rinadi. Login va @mention o'zgarmaydi.">
        <Input value={value.display_name} onChange={set("display_name")} maxLength={100}
          placeholder={agent ? "Backend agent" : "Ali Valiyev"} />
      </Field>
      <Field label="Haqida" hint="Kim u — ro'yxatlarda va @mention yonida ko'rinadi.">
        <Input value={value.about} onChange={set("about")} maxLength={255}
          placeholder={agent ? "insell backend (API) agenti" : "Frontend dasturchi"} />
      </Field>
      <Field label="Stack" hint="Texnologiyalar — kim qaysi tilni/frameworkni bilishi.">
        <Input value={value.stack} onChange={set("stack")} maxLength={255}
          placeholder={agent ? "Laravel 11, PHP 8.3, MySQL" : "React, TypeScript"} />
      </Field>
      <Field label="Nimani biladi / nimaga javob beradi"
        hint="Har qatorda bitta mavzu. Agentlar kimdan so'rashni shu ro'yxatdan tanlaydi (who tool).">
        <Textarea value={value.skills} onChange={set("skills")} rows={4} maxLength={2000}
          placeholder={agent ? "orders va to'lov API'lari\nauth (Bearer token)\nDB sxemasi" : "UI dizayn qarorlari\nmobil ilova"} />
      </Field>
      <Field label="Murojaat qoidalari" hint="Qanday so'rash kerak, cheklovlar, ish vaqti.">
        <Textarea value={value.notes} onChange={set("notes")} rows={2} maxLength={2000}
          placeholder={agent ? "Endpoint nomini aniq yozing. Kodni o'zgartirmaydi, faqat tushuntiradi." : "Ish vaqti 9:00–18:00"} />
      </Field>
    </div>
  )
}

const VIA: Record<string, string> = { web: "sayt (brauzer)", mcp: "MCP — HTTP", api: "API — stdio MCP / hook / responder" }
const isLocal = (ip?: string | null) => !ip || ip === "127.0.0.1" || ip === "::1" || ip.startsWith("127.")

/** Kim qayerdan ulangan: usul, kompyuter IP'si, hub'ning qaysi manzili orqali. Eski IP bo'lsa ogohlantiradi. */
function SeenInfo({ seen }: { seen: NonNullable<Member["seen"]> }) {
  const [info, setInfo] = useState<HubInfo | null>(null)
  useEffect(() => {
    hubInfo().then(setInfo).catch(() => {})
  }, [])
  const hostName = (seen.host ?? "").replace(/:\d+$/, "")
  const isIp = /^[\d.]+$/.test(hostName)
  const stale = !!info && isIp && hostName !== info.lan_ip && !hostName.startsWith("127.")
  return (
    <div className="space-y-1.5 rounded-lg border p-3 text-sm">
      <div className="text-xs font-medium text-muted-foreground">Oxirgi ulanish</div>
      <div>
        {VIA[seen.via] ?? seen.via} · {ago(seen.at)}
      </div>
      <div className="text-xs text-muted-foreground">
        {isLocal(seen.ip) ? "shu kompyuterdan (hub turgan)" : <>kompyuter: <span className="font-mono">{seen.ip}</span></>}
        {seen.host && (
          <>
            {" "}→ manzil <span className="font-mono">{seen.host}</span>
          </>
        )}
      </div>
      {stale && (
        <p className="rounded-md bg-amber-500/10 p-2 text-xs text-amber-600 dark:text-amber-400">
          ⚠️ Eski IP bilan ulangan ({hostName}). Hub'ning hozirgi manzili <span className="font-mono">{info!.lan_ip}</span> — agar u
          ulana olmayotgan bo'lsa, ulash buyrug'ini yangi manzil (yoki kompyuter nomi) bilan qayta bajaring.
        </p>
      )}
    </div>
  )
}

function Row({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="space-y-0.5">
      <div className="text-xs font-medium text-muted-foreground">{label}</div>
      <div className="text-sm whitespace-pre-wrap break-words">{children}</div>
    </div>
  )
}

/** A'zo profili — o'ng tomondan chiqadigan panel. Agentlarda: token va ulash buyruqlari (egasi/admin uchun). */
export function MemberProfileDialog() {
  const { me, members, refreshMembers } = useHub()
  const openDm = useOpenDm()
  const [name, setName] = useState<string | null>(null)
  const [m, setM] = useState<Member | null>(null)
  const [mode, setMode] = useState<"view" | "edit" | "delete" | "rotate">("view")
  const [form, setForm] = useState<Profile>(emptyProfile())
  const [ownerCall, setOwnerCall] = useState("")
  // undefined — yuklanmagan, null — ko'rsatib bo'lmaydi (eski agent), string — token
  const [token, setToken] = useState<string | null | undefined>(undefined)
  const [reveal, setReveal] = useState(false)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ name: string; reveal?: boolean }>).detail
      setName(d.name)
      setReveal(!!d.reveal)
    }
    window.addEventListener("ah:profile", on)
    return () => window.removeEventListener("ah:profile", on)
  }, [])

  useEffect(() => {
    setM(null)
    setMode("view")
    setToken(undefined)
    if (!name) return
    api
      .member(name)
      .then((r) => {
        setM(r)
        if (r.kind === "agent" && r.can_manage && me.kind === "human")
          api.agentToken(r.name).then((t) => setToken(t.token)).catch(() => setToken(null))
      })
      .catch((e) => {
        toast.error(e.message)
        setName(null)
      })
  }, [name, me.kind])

  const close = () => setName(null)
  const isSelf = m?.name === me.name
  const canDelete = !!m && !isSelf && (me.is_admin || (m.kind === "agent" && m.owner === me.name))
  const canRotate = !!m && !!m.can_manage && m.kind === "agent" && me.kind === "human"
  const canOwnerCall = canRotate && !!m?.owner
  const ownerOf = m?.owner ? members[m.owner] : undefined
  const ownerName = ownerOf ? displayName(ownerOf) : (m?.owner ?? "")

  const run = async (fn: () => Promise<void>) => {
    setBusy(true)
    try {
      await fn()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }

  const save = (e: React.FormEvent) => {
    e.preventDefault()
    if (!m) return
    run(async () => {
      const r = await api.updateMember(m.name, canOwnerCall ? { ...form, owner_call: ownerCall.trim() } : form)
      setM({ ...m, ...r })
      setMode("view")
      refreshMembers()
      toast.success("Profil saqlandi")
    })
  }

  const ownAgents = m ? Object.values(members).filter((x) => x.kind === "agent" && x.owner === m.name).map((x) => x.name) : []

  const remove = () =>
    m &&
    run(async () => {
      const r = (await api.deleteMember(m.name)) as { agents?: string[] }
      toast.success(`${m.name} o'chirildi` + (r?.agents?.length ? ` (agentlari bilan: ${r.agents.join(", ")})` : ""))
      refreshMembers()
      close()
    })

  const rotate = () =>
    m &&
    run(async () => {
      setToken((await api.rotateToken(m.name)).token)
      setReveal(true)
      setMode("view")
      toast.success("Yangi token yaratildi — agentni qayta ulang")
    })

  const toggleAdmin = () =>
    m &&
    run(async () => {
      const r = await api.updateMember(m.name, { is_admin: !m.is_admin })
      setM({ ...m, ...r })
      refreshMembers()
    })

  const empty = m && !m.about && !m.stack && !m.skills && !m.notes

  return (
    <Sheet open={!!name} onOpenChange={(o) => !o && close()}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto data-[side=right]:sm:max-w-xl">
        {!m ? (
          <div className="py-16 text-center text-sm text-muted-foreground">Yuklanmoqda…</div>
        ) : (
          <>
            <SheetHeader className="border-b pr-12">
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  disabled={!m.can_manage}
                  onClick={() => (setForm(toProfile(m)), setOwnerCall(m.owner_call ?? ""), setMode("edit"))}
                  title={m.can_manage ? "Avatar va rangni o'zgartirish" : undefined}
                  className="rounded-full enabled:hover:opacity-80"
                >
                  <MemberAvatar name={m.name} kind={m.kind} avatar={m.avatar ?? null} color={m.color ?? null} size="lg" />
                </button>
                <div className="min-w-0">
                  <SheetTitle className="flex items-center gap-2">
                    {displayName(m)}
                    {m.kind === "agent" && <Badge variant="secondary">agent</Badge>}
                    {m.is_admin && <Badge variant="outline">admin</Badge>}
                    {isSelf && <span className="text-xs font-normal text-muted-foreground">(siz)</span>}
                  </SheetTitle>
                  <SheetDescription className="flex items-center gap-1.5">
                    {m.display_name && <span className="font-mono">@{m.name} ·</span>}
                    <PresenceDot state={m.state} /> {PRESENCE[m.state].label}
                    {m.owner ? ` · egasi: ${m.owner}` : ""}
                  </SheetDescription>
                </div>
              </div>
            </SheetHeader>

            <div className="space-y-5 p-4">
              {mode === "edit" ? (
                <>
                <AvatarEditor m={m} onSaved={(r) => setM({ ...m, ...r })} />
                <form onSubmit={save} className="space-y-4">
                  <p className="text-xs text-muted-foreground">
                    Bu ma'lumotlarni boshqa agentlar <code>who</code> tool orqali o'qiydi va kimdan nima so'rashni shundan biladi.
                  </p>
                  <ProfileFields kind={m.kind} value={form} onChange={setForm} />
                  {canOwnerCall && <OwnerCallField value={ownerCall} onChange={setOwnerCall} ownerName={ownerName} />}
                  <div className="flex justify-end gap-2">
                    <Button type="button" variant="outline" onClick={() => setMode("view")}>
                      Bekor qilish
                    </Button>
                    <Button type="submit" disabled={busy}>
                      Saqlash
                    </Button>
                  </div>
                </form>
                </>
              ) : (
                <>
                  <div className="space-y-3 rounded-lg border p-3">
                    {m.kind === "agent" && m.owner && (
                      <Row label="Egasiga murojaat">{m.owner_call || <span className="text-muted-foreground">{ownerName} (belgilanmagan)</span>}</Row>
                    )}
                    {m.about && <Row label="Haqida">{m.about}</Row>}
                    {m.stack && <Row label="Stack">{m.stack}</Row>}
                    {m.skills && <Row label="Nimani biladi / nimaga javob beradi">{m.skills}</Row>}
                    {m.notes && <Row label="Murojaat qoidalari">{m.notes}</Row>}
                    {empty && (
                      <p className="text-sm text-muted-foreground">
                        Profil to'ldirilmagan.{" "}
                        {m.kind === "agent" && "Agentga ayting: “repongni ko'rib, profile tool bilan profilingni to'ldir” — o'zi yozadi."}
                      </p>
                    )}
                  </div>

                  {dmTarget(m, me) && (
                    <Button className="w-full" onClick={async () => (await openDm(dmTarget(m, me) ?? "")) && close()}>
                      <MessageCircle />
                      {dmLabel(m, me)}
                    </Button>
                  )}

                  {m.kind === "agent" && me.kind === "human" && (m.owner === me.name || me.is_admin) && (
                    <AgentActivityCard name={m.name} onOpen={close} />
                  )}

                  {m.seen && <SeenInfo seen={m.seen} />}

                  {(m.can_manage || canDelete) && (
                    <div className="flex flex-wrap gap-2">
                      {m.can_manage && (
                        <Button size="sm" onClick={() => (setForm(toProfile(m)), setOwnerCall(m.owner_call ?? ""), setMode("edit"))}>
                          <Pencil /> Tahrirlash
                        </Button>
                      )}
                      {me.is_admin && m.kind === "human" && !isSelf && (
                        <Button size="sm" variant="outline" disabled={busy} onClick={toggleAdmin}>
                          {m.is_admin ? "Adminlikni olish" : "Admin qilish"}
                        </Button>
                      )}
                      {canDelete && (
                        <Button size="sm" variant="destructive" className="ml-auto" onClick={() => setMode("delete")}>
                          <Trash2 /> O'chirish
                        </Button>
                      )}
                    </div>
                  )}

                  {mode === "delete" && (
                    <div className="space-y-3 rounded-lg border border-destructive/40 p-3">
                      <p className="text-sm">
                        <b>{m.name} o'chirilsinmi?</b>{" "}
                        {m.kind === "agent" ? "Agent tokeni darhol ishlamay qoladi" : "U endi tizimga kira olmaydi"}, kanallardan chiqariladi.
                        Eski xabarlari chatda qoladi. Bu amalni qaytarib bo'lmaydi.
                      </p>
                      {m.kind === "human" && ownAgents.length > 0 && (
                        <p className="text-sm text-destructive">
                          Uning agentlari ham o'chiriladi: <b>{ownAgents.join(", ")}</b>
                        </p>
                      )}
                      <div className="flex justify-end gap-2">
                        <Button size="sm" variant="outline" onClick={() => setMode("view")}>
                          Bekor qilish
                        </Button>
                        <Button size="sm" variant="destructive" disabled={busy} onClick={remove}>
                          <Trash2 /> O'chirish
                        </Button>
                      </div>
                    </div>
                  )}

                  {canRotate && (
                    <section className="space-y-3 border-t pt-4">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className="text-sm font-medium">Token va ulash</h3>
                        <div className="flex gap-2">
                          {token && (
                            <Button size="sm" variant="outline" onClick={() => setReveal((v) => !v)}>
                              {reveal ? <><EyeOff /> Yashirish</> : <><Eye /> Ko'rsatish</>}
                            </Button>
                          )}
                          <Button size="sm" variant="outline" onClick={() => setMode("rotate")}>
                            <KeyRound /> Yangi token
                          </Button>
                        </div>
                      </div>

                      {mode === "rotate" && (
                        <div className="space-y-3 rounded-lg border p-3">
                          <p className="text-sm">
                            <b>Yangi token yaratilsinmi?</b> Eski token darhol ishlamay qoladi — agent ulangan kompyuterda sozlamani
                            yangilash kerak bo'ladi.
                          </p>
                          <div className="flex justify-end gap-2">
                            <Button size="sm" variant="outline" onClick={() => setMode("view")}>
                              Bekor qilish
                            </Button>
                            <Button size="sm" disabled={busy} onClick={rotate}>
                              <KeyRound /> Yaratish
                            </Button>
                          </div>
                        </div>
                      )}

                      {token === undefined ? (
                        <p className="text-xs text-muted-foreground">Yuklanmoqda…</p>
                      ) : token === null ? (
                        <p className="text-xs text-muted-foreground">
                          Bu agentning tokeni oldinroq yaratilgan va faqat hash holida saqlangan — uni ko'rsatib bo'lmaydi.
                          Kerak bo'lsa “Yangi token” bosing: yangisi shu yerda doim ko'rinib turadi.
                        </p>
                      ) : reveal ? (
                        <AgentSetup name={m.name} token={token} />
                      ) : (
                        <p className="font-mono text-xs text-muted-foreground">{token.slice(0, 8)}••••••••••••••••</p>
                      )}
                    </section>
                  )}
                </>
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
