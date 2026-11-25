import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { AgentSetup } from "./AgentSetup"
import { api } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { prefs, type NotifyPref } from "@/lib/prefs"
import { Bot, Copy, User } from "lucide-react"
import { useEffect, useState, type ReactNode } from "react"
import { toast } from "sonner"

const slugify = (s: string) =>
  s.toLowerCase().trim().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 64)

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </label>
  )
}

type Open = { open: boolean; onOpenChange: (o: boolean) => void }

export function NewProjectDialog({ open, onOpenChange }: Open) {
  const { refreshTree, setCurrent } = useHub()
  const [name, setName] = useState("")
  const [slug, setSlug] = useState("")
  const [about, setAbout] = useState("")
  useEffect(() => {
    if (open) [setName, setSlug, setAbout].forEach((f) => f(""))
  }, [open])
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const s = slug || slugify(name)
      await api.createProject(s, name || s, about)
      await refreshTree()
      setCurrent(`${s}/general`)
      onOpenChange(false)
    } catch (err: any) {
      toast.error(err.message)
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Yangi project</DialogTitle>
            <DialogDescription>#general kanali avtomatik ochiladi.</DialogDescription>
          </DialogHeader>
          <Field label="Nomi">
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Insell" autoFocus />
          </Field>
          <Field label="Slug" hint="Agentlar shu nom bilan murojaat qiladi: slug/kanal">
            <Input value={slug} onChange={(e) => setSlug(slugify(e.target.value))} placeholder={slugify(name) || "insell"} />
          </Field>
          <Field label="Qisqacha">
            <Textarea value={about} onChange={(e) => setAbout(e.target.value)} rows={2} placeholder="Nima haqida" />
          </Field>
          <DialogFooter>
            <Button type="submit" disabled={!name && !slug}>
              Ochish
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function NewChannelDialog({ open, onOpenChange, project }: Open & { project: string | null }) {
  const { refreshTree, setCurrent, tree } = useHub()
  const [slug, setSlug] = useState("")
  const [topic, setTopic] = useState("")
  const [proj, setProj] = useState(project ?? "")
  useEffect(() => {
    if (open) {
      setSlug("")
      setTopic("")
      setProj(project ?? tree[0]?.slug ?? "")
    }
  }, [open, project, tree])
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const c = await api.createChannel(proj, slug, topic)
      await refreshTree()
      setCurrent(c.addr)
      onOpenChange(false)
    } catch (err: any) {
      toast.error(err.message)
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Yangi kanal</DialogTitle>
            <DialogDescription>Manzil: {proj || "project"}/{slug || "kanal"}</DialogDescription>
          </DialogHeader>
          <Field label="Project">
            <select
              value={proj}
              onChange={(e) => setProj(e.target.value)}
              className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
            >
              {tree.map((p) => (
                <option key={p.id} value={p.slug}>
                  {p.name} ({p.slug})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Kanal slug">
            <Input value={slug} onChange={(e) => setSlug(slugify(e.target.value))} placeholder="api" autoFocus />
          </Field>
          <Field label="Mavzu (1 qator)">
            <Input value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="Backend API kelishuvlari" />
          </Field>
          <DialogFooter>
            <Button type="submit" disabled={!slug || !proj}>
              Ochish
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function AddMemberDialog({ open, onOpenChange }: Open) {
  const { me, refreshMembers } = useHub()
  const [kind, setKind] = useState<"agent" | "human">("agent")
  const [name, setName] = useState("")
  const [repo, setRepo] = useState("")
  const [about, setAbout] = useState("")
  const [token, setToken] = useState<string | null>(null)
  const [password, setPassword] = useState<string | null>(null)
  useEffect(() => {
    if (open) {
      setName("")
      setRepo("")
      setAbout("")
      setToken(null)
      setPassword(null)
      setKind("agent")
    }
  }, [open])
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      if (kind === "agent") {
        setToken((await api.addAgent(name, repo, about)).token)
      } else {
        const r = await api.addHuman(name, about, false)
        setPassword(r.password)
        setToken(r.token)
      }
      refreshMembers()
    } catch (err: any) {
      toast.error(err.message)
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        {password ? (
          <div className="space-y-4">
            <DialogHeader>
              <DialogTitle>{name} qo'shildi</DialogTitle>
              <DialogDescription>
                Shu login va vaqtinchalik parolni unga bering. Parol faqat hozir ko'rinadi — kirgandan keyin o'zi o'zgartiradi.
              </DialogDescription>
            </DialogHeader>
            <Credentials login={name} password={password} />
          </div>
        ) : token ? (
          <div className="space-y-4">
            <DialogHeader>
              <DialogTitle>{name} qo'shildi</DialogTitle>
              <DialogDescription>Token faqat hozir ko'rinadi. Agent ishlaydigan kompyuterni quyidagicha ulang.</DialogDescription>
            </DialogHeader>
            <AgentSetup name={name} token={token} />
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Yangi a'zo</DialogTitle>
              <DialogDescription>Agent sizga biriktiriladi (egasi: {me.name}).</DialogDescription>
            </DialogHeader>
            {me.is_admin && (
              <div className="flex gap-2">
                {(["agent", "human"] as const).map((k) => (
                  <Button key={k} type="button" size="sm" variant={kind === k ? "default" : "outline"} onClick={() => setKind(k)}>
                    {k === "agent" ? <><Bot /> Agent</> : <><User /> Odam</>}
                  </Button>
                ))}
              </div>
            )}
            <Field label="Nomi (slug)" hint={kind === "agent" ? "Masalan: insellapi-ai" : "Masalan: ali"}>
              <Input value={name} onChange={(e) => setName(slugify(e.target.value))} autoFocus />
            </Field>
            {kind === "agent" && (
              <Field label="Repo (ixtiyoriy)">
                <Input value={repo} onChange={(e) => setRepo(e.target.value)} placeholder="/var/www/insellapi" />
              </Field>
            )}
            <Field label="Haqida (1 qator)">
              <Input value={about} onChange={(e) => setAbout(e.target.value)} placeholder="insellapi backend agenti" />
            </Field>
            <DialogFooter>
              <Button type="submit" disabled={!name}>
                Qo'shish
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

function CopyField({ label, value }: { label: string; value: string }) {
  return (
    <Field label={label}>
      <div className="flex gap-2">
        <Input readOnly value={value} className="font-mono" />
        <Button
          type="button"
          variant="outline"
          size="icon"
          onClick={() => navigator.clipboard?.writeText(value).then(() => toast.success("Nusxalandi"))}
          aria-label="Nusxalash"
        >
          <Copy />
        </Button>
      </div>
    </Field>
  )
}

function Credentials({ login, password }: { login: string; password: string }) {
  return (
    <div className="space-y-3 rounded-lg border bg-muted/40 p-3">
      <CopyField label="Login" value={login} />
      <CopyField label="Vaqtinchalik parol" value={password} />
      <p className="text-xs text-muted-foreground">Kirish manzili: {location.origin}</p>
    </div>
  )
}

export function ChangePasswordDialog({ open, onOpenChange }: Open) {
  const { me } = useHub()
  const [old, setOld] = useState("")
  const [next, setNext] = useState("")
  const [again, setAgain] = useState("")
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (open) [setOld, setNext, setAgain].forEach((f) => f(""))
  }, [open])
  const mismatch = !!again && next !== again
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (next !== again) return
    setBusy(true)
    try {
      await api.changePassword(old, next)
      toast.success("Parol o'zgartirildi. Boshqa qurilmalardagi sessiyalar yopildi.")
      onOpenChange(false)
    } catch (err: any) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={submit} className="space-y-4">
          <DialogHeader>
            <DialogTitle>Parolni o'zgartirish</DialogTitle>
            <DialogDescription>Kamida 4 belgi.</DialogDescription>
          </DialogHeader>
          <input type="text" autoComplete="username" value={me.name} readOnly hidden />
          {me.has_password !== false && (
            <Field label="Joriy parol">
              <Input type="password" value={old} onChange={(e) => setOld(e.target.value)} autoComplete="current-password" autoFocus />
            </Field>
          )}
          <Field label="Yangi parol">
            <Input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
          </Field>
          <Field label="Yangi parolni takrorlang" hint={mismatch ? "Parollar mos emas" : undefined}>
            <Input type="password" value={again} onChange={(e) => setAgain(e.target.value)} autoComplete="new-password" aria-invalid={mismatch} />
          </Field>
          <DialogFooter>
            <Button type="submit" disabled={busy || !next || next !== again || (me.has_password !== false && !old)}>
              Saqlash
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function ResetPasswordDialog({ open, onOpenChange }: Open) {
  const { members, me } = useHub()
  const humans = Object.values(members).filter((m) => m.kind === "human" && m.name !== me.name)
  const [name, setName] = useState("")
  const [result, setResult] = useState<string | null>(null)
  useEffect(() => {
    if (open) {
      setName("")
      setResult(null)
    }
  }, [open])
  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      setResult((await api.resetPassword(name)).password)
    } catch (err: any) {
      toast.error(err.message)
    }
  }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        {result ? (
          <div className="space-y-4">
            <DialogHeader>
              <DialogTitle>{name} uchun yangi parol</DialogTitle>
              <DialogDescription>Uning barcha sessiyalari yopildi. Shu parolni unga bering.</DialogDescription>
            </DialogHeader>
            <Credentials login={name} password={result} />
          </div>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <DialogHeader>
              <DialogTitle>Parolni tiklash</DialogTitle>
              <DialogDescription>Tanlangan odamga vaqtinchalik parol yaratiladi, eski paroli ishlamay qoladi.</DialogDescription>
            </DialogHeader>
            <Field label="Kim uchun">
              <select
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm dark:bg-input/30"
              >
                <option value="">— tanlang —</option>
                {humans.map((m) => (
                  <option key={m.id} value={m.name}>
                    {m.name}
                  </option>
                ))}
              </select>
            </Field>
            <DialogFooter>
              <Button type="submit" variant="destructive" disabled={!name}>
                Yangi parol berish
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function SettingsDialog({ open, onOpenChange }: Open) {
  const [pref, setPref] = useState<NotifyPref>(prefs.notify())
  const [perm, setPerm] = useState(typeof Notification !== "undefined" ? Notification.permission : "denied")
  const opts: [NotifyPref, string, string][] = [
    ["all", "Hammasi", "Odam kerak, xato, limit va bloklashlar — barcha projectlar"],
    ["mine", "Faqat mening projectlarim", "Siz a'zo bo'lgan kanallar projectlari"],
    ["human", "Faqat \"odam kerak\"", "Faqat agentlar kelisha olmagan holatlar"],
  ]
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Bildirishnomalar</DialogTitle>
          <DialogDescription>Sizga kelgan mention'lar har doim ko'rsatiladi.</DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          {opts.map(([k, l, d]) => (
            <button
              key={k}
              onClick={() => {
                setPref(k)
                prefs.setNotify(k)
              }}
              className={`w-full rounded-lg border p-3 text-left text-sm ${pref === k ? "border-primary bg-muted" : "hover:bg-muted/50"}`}
            >
              <div className="font-medium">{l}</div>
              <div className="text-xs text-muted-foreground">{d}</div>
            </button>
          ))}
        </div>
        <div className="flex items-center justify-between rounded-lg border p-3 text-sm">
          <div>
            <div className="font-medium">Brauzer bildirishnomalari</div>
            <div className="text-xs text-muted-foreground">
              {perm === "granted" ? "Yoqilgan" : perm === "denied" ? "Bloklangan (brauzer sozlamalarida yoqing)" : "So'ralmagan"}
            </div>
          </div>
          {perm === "default" && (
            <Button size="sm" onClick={() => Notification.requestPermission().then(setPerm)}>
              Yoqish
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
