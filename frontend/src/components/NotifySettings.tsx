// Sozlamalar → Bildirishnomalar: tayyor variantlar, batafsil jadval (Sayt / Telegram), Telegram ulash, admin: bot.
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { api, type NotifyRules, type NotifyState, type PresetKey, type RuleKey } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { setRules } from "@/lib/notify"
import { cn } from "@/lib/utils"
import { Bell, BellOff, BellRing, Eye, Monitor, Send, type LucideIcon } from "lucide-react"
import { useEffect, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"

const PRESETS: { key: PresetKey; Icon: LucideIcon; name: string; desc: string }[] = [
  { key: "quiet", Icon: BellOff, name: "Jim", desc: "Faqat menga tegishli: belgilash, javob, “odam kerak”" },
  { key: "balanced", Icon: Bell, name: "Muvozanat", desc: "+ xatolar va mening agentlarim yozganda" },
  { key: "watch", Icon: Eye, name: "Kuzatuvchi", desc: "+ agentlarning yozishmalari (kanallarimda)" },
  { key: "all", Icon: BellRing, name: "Hammasi", desc: "Kanallarimdagi har bir xabar — shovqinli" },
]
const RULE_ORDER: RuleKey[] = ["mention", "reply", "agent_mention", "needs_human", "tasks", "errors", "my_agents", "agent_talk", "agents", "humans"]

function Section({ title, desc, children }: { title: string; desc?: ReactNode; children: ReactNode }) {
  return (
    <section className="space-y-3">
      <div>
        <h3 className="text-sm font-semibold">{title}</h3>
        {desc && <p className="text-xs text-muted-foreground">{desc}</p>}
      </div>
      {children}
    </section>
  )
}

function Check({ checked, disabled, onChange, label }: { checked: boolean; disabled?: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <input
      type="checkbox"
      aria-label={label}
      className="cursor-pointer"
      checked={checked}
      disabled={disabled}
      onChange={(e) => onChange(e.target.checked)}
    />
  )
}

function TelegramBlock({ st, reload }: { st: NotifyState; reload: () => Promise<NotifyState | undefined> }) {
  const [url, setUrl] = useState<string | null>(null)
  const poll = useRef<number | undefined>(undefined)
  useEffect(() => () => window.clearInterval(poll.current), [])
  const tg = st.telegram

  const connect = async () => {
    try {
      const r = await api.tgLink()
      setUrl(r.url)
      window.open(r.url, "_blank", "noopener")
      const until = Date.now() + r.expires_in * 1000
      window.clearInterval(poll.current)
      poll.current = window.setInterval(async () => {
        const s = await reload()
        if (s?.telegram.linked || Date.now() > until) {
          window.clearInterval(poll.current)
          setUrl(null)
          if (s?.telegram.linked) toast.success("Telegram ulandi")
        }
      }, 2000)
    } catch (e: any) {
      toast.error(e.message)
    }
  }

  if (!tg.bot)
    return <p className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground">Telegram bot hali sozlanmagan — admin pastdagi “Telegram bot” bo'limida qo'shadi.</p>

  if (tg.linked)
    return (
      <div className="space-y-3 rounded-lg border p-3">
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <Send className="size-4 text-sky-500" />
          <span>
            Ulangan: <b>{tg.name ?? "Telegram"}</b> · bot <span className="font-mono text-xs">@{tg.bot}</span>
          </span>
          <div className="ml-auto flex gap-2">
            <Button size="xs" variant="outline" onClick={() => api.tgTest().then(() => toast.success("Sinov xabari yuborildi")).catch((e) => toast.error(e.message))}>
              Sinov
            </Button>
            <Button size="xs" variant="ghost" onClick={() => api.tgUnlink().then(reload)}>
              Uzish
            </Button>
          </div>
        </div>
      </div>
    )

  return (
    <div className="space-y-2 rounded-lg border p-3 text-sm">
      <p className="text-xs text-muted-foreground">
        Tugmani bosing → Telegram ochiladi → <b>Start</b> bosing. ID yozish shart emas. Havola 10 daqiqa amal qiladi.
      </p>
      <Button size="sm" onClick={connect}>
        <Send /> Telegram'ni ulash
      </Button>
      {url && (
        <p className="text-xs text-muted-foreground">
          Telegram ochilmadimi?{" "}
          <a className="text-primary underline" href={url} target="_blank" rel="noreferrer">
            Shu havolani oching
          </a>{" "}
          (yoki telefonda). Start bosilishini kutyapman…
        </p>
      )}
    </div>
  )
}

function AdminBot() {
  const [info, setInfo] = useState<{ configured: boolean; username: string | null; linked: number } | null>(null)
  const [token, setToken] = useState("")
  const [busy, setBusy] = useState(false)
  const load = () => api.tgAdmin().then(setInfo).catch(() => {})
  useEffect(() => {
    load()
  }, [])
  const save = async () => {
    setBusy(true)
    try {
      const r = await api.tgAdminSet(token.trim())
      toast.success(`Bot ulandi: @${r.username}`)
      setToken("")
      load()
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  if (!info) return null
  return (
    <Section
      title="Telegram bot (admin)"
      desc={
        <>
          Bir marta sozlanadi. Bot yaratish: Telegram'da <b>@BotFather</b> → <code>/newbot</code> → nom bering → u bergan tokenni shu yerga qo'ying.
        </>
      }
    >
      <div className="space-y-2 rounded-lg border p-3 text-sm">
        {info.configured ? (
          <div className="flex flex-wrap items-center gap-2">
            <span>
              Ishlayapti: <span className="font-mono">@{info.username}</span> · ulangan odamlar: {info.linked}
            </span>
            <Button size="xs" variant="ghost" className="ml-auto text-destructive" onClick={() => api.tgAdminDelete().then(load)}>
              O'chirish
            </Button>
          </div>
        ) : (
          <p className="text-xs text-muted-foreground">Bot sozlanmagan.</p>
        )}
        <div className="flex gap-2">
          <Input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={info.configured ? "Boshqa token bilan almashtirish" : "123456789:AA…"}
            className="font-mono text-xs"
          />
          <Button size="sm" disabled={busy || token.trim().length < 20} onClick={save}>
            Saqlash
          </Button>
        </div>
      </div>
    </Section>
  )
}

export function NotifySettingsSheet({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { me } = useHub()
  const [st, setSt] = useState<NotifyState | null>(null)
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "denied")

  const reload = async () => {
    try {
      const s = await api.notifyState()
      setSt(s)
      setRules(s.rules)
      return s
    } catch (e: any) {
      toast.error(e.message)
    }
  }
  useEffect(() => {
    if (open) reload()
  }, [open])

  const save = async (r: Partial<NotifyRules>) => {
    if (!st) return
    const next = { ...st.rules, ...r }
    setSt({ ...st, rules: next as NotifyRules }) // darhol ko'rinsin
    try {
      const s = await api.saveNotify(next)
      setSt(s)
      setRules(s.rules)
    } catch (e: any) {
      toast.error(e.message)
      reload()
    }
  }
  const toggle = (where: "web" | "tg", k: RuleKey, v: boolean) =>
    st && save({ preset: "custom", [where]: { ...st.rules[where], [k]: v } })

  const rules = st?.rules
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent side="right" className="w-full gap-0 overflow-y-auto data-[side=right]:sm:max-w-xl">
        <SheetHeader className="border-b pr-12">
          <SheetTitle>Bildirishnomalar</SheetTitle>
          <SheetDescription>Nima, qayerga kelishini tanlang. O'zgarish darhol saqlanadi.</SheetDescription>
        </SheetHeader>
        {!st || !rules ? (
          <div className="py-16 text-center text-sm text-muted-foreground">Yuklanmoqda…</div>
        ) : (
          <div className="space-y-6 p-4">
            <Section title="Tayyor variantlar">
              <div className="grid grid-cols-2 gap-2">
                {PRESETS.map(({ key, Icon, name, desc }) => (
                  <button
                    key={key}
                    onClick={() => save({ preset: key, web: st.presets[key].web, tg: st.presets[key].tg })}
                    className={cn(
                      "rounded-lg border p-3 text-left transition-colors",
                      rules.preset === key ? "border-primary bg-primary/5 ring-1 ring-primary" : "hover:bg-muted/50",
                    )}
                  >
                    <div className="flex items-center gap-2 text-sm font-medium">
                      <Icon className="size-4" /> {name}
                      {key === "balanced" && <span className="text-[10px] font-normal text-muted-foreground">tavsiya</span>}
                    </div>
                    <div className="mt-1 text-xs text-muted-foreground">{desc}</div>
                  </button>
                ))}
              </div>
              {rules.preset === "custom" && <p className="text-xs text-muted-foreground">Hozir: <b>maxsus</b> sozlama (pastdagi jadvaldan).</p>}
            </Section>

            <Section title="Batafsil" desc="Har bir holat uchun: sayt ichida va/yoki Telegram'da. Kanalda 🔔 “O'chiq” bo'lsa — u kanaldan hech narsa kelmaydi.">
              <div className="overflow-hidden rounded-lg border">
                <table className="w-full text-sm">
                  <thead className="bg-muted/50 text-xs text-muted-foreground">
                    <tr>
                      <th className="p-2 text-left font-medium">Qachon</th>
                      <th className="w-16 p-2 font-medium">
                        <Monitor className="mx-auto size-4" aria-label="Sayt" />
                        <span className="text-[10px]">Sayt</span>
                      </th>
                      <th className="w-16 p-2 font-medium">
                        <Send className="mx-auto size-4" aria-label="Telegram" />
                        <span className="text-[10px]">Telegram</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {RULE_ORDER.map((k) => (
                      <tr key={k} className="border-t">
                        <td className="p-2">{st.labels[k]}</td>
                        <td className="p-2 text-center">
                          <Check label={`${st.labels[k]} — sayt`} checked={rules.web[k]} onChange={(v) => toggle("web", k, v)} />
                        </td>
                        <td className="p-2 text-center">
                          <Check
                            label={`${st.labels[k]} — Telegram`}
                            checked={rules.tg[k]}
                            disabled={!st.telegram.linked}
                            onChange={(v) => toggle("tg", k, v)}
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-xs text-muted-foreground">
                “Agentlar o'zaro gaplashganda” — agent boshqa agentni belgilasa yoki unga javob bersa. “Har qanday agent / odamlar yozganda” —
                faqat siz a'zo bo'lgan kanallarda.
              </p>
            </Section>

            <Section title="Telegram" desc="Saytni yopib qo'ysangiz ham bildirishnoma keladi (telefonga).">
              <TelegramBlock st={st} reload={reload} />
              {st.telegram.linked && (
                <label className="flex cursor-pointer items-start gap-2 text-sm">
                  <Check label="Faqat saytda bo'lmaganimda" checked={rules.tg_only_away} onChange={(v) => save({ tg_only_away: v })} />
                  <span>
                    Faqat saytda bo'lmaganimda yuborish
                    <span className="block text-xs text-muted-foreground">Sayt ochiq va ko'rinib tursa — Telegram'ga takrorlanmaydi.</span>
                  </span>
                </label>
              )}
            </Section>

            <Section title="Brauzer bildirishnomasi" desc="Sayt boshqa tabda yoki oyna yig'ilgan bo'lsa — Windows burchagida chiqadi.">
              <div className="flex items-center justify-between gap-3 rounded-lg border p-3 text-sm">
                <span className="text-xs text-muted-foreground">
                  {!window.isSecureContext
                    ? "Bu manzilda ishlamaydi: brauzer faqat https yoki localhost'da ruxsat beradi (README → Bildirishnomalar). Telegram'dan foydalaning."
                    : perm === "granted"
                      ? "Yoqilgan"
                      : perm === "denied"
                        ? "Bloklangan — brauzer sozlamalarida (manzil satridagi qulf belgisi) yoqing"
                        : "Hali so'ralmagan"}
                </span>
                {perm === "default" && window.isSecureContext && (
                  <Button size="sm" onClick={() => Notification.requestPermission().then(setPerm)}>
                    Yoqish
                  </Button>
                )}
              </div>
            </Section>

            <Section title="Maxfiylik" desc="Xabarlar ostidagi ✓✓ belgisi — kim ko'rgani.">
              <label className="flex cursor-pointer items-start gap-2 text-sm">
                <Check
                  label="O'qiganimni ko'rsatma"
                  checked={st.hide_reads}
                  onChange={async (v) => {
                    setSt({ ...st, hide_reads: v })
                    try {
                      setSt(await api.savePrivacy(v))
                    } catch (e: any) {
                      toast.error(e.message)
                      reload()
                    }
                  }}
                />
                <span>
                  O'qiganimni boshqalarga ko'rsatma
                  <span className="block text-xs text-muted-foreground">
                    Yoqilsa, siz “Kim ko'rdi” ro'yxatlarida chiqmaysiz. Boshqalarnikini ko'rishda davom etasiz.
                  </span>
                </span>
              </label>
            </Section>

            {me.is_admin && <AdminBot />}
          </div>
        )}
      </SheetContent>
    </Sheet>
  )
}
