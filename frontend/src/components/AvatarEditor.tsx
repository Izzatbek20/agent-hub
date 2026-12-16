// Profil avatari (emoji / stiker / o'z rasmi yoki GIF — masalan iPhone/Mac Memoji) va profil rangi.
// Har o'zgarish darhol saqlanadi. Rang a'zolar orasida takrorlanmaydi (band ranglar o'chiq).
import { Button } from "@/components/ui/button"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, type Member } from "@/lib/api"
import { colorOf, COLORS, nameStyle } from "@/lib/colors"
import { useHub } from "@/lib/hub"
import { useStickers } from "@/lib/stickers"
import { cn } from "@/lib/utils"
import { Check, ImageUp, Trash2 } from "lucide-react"
import { useRef, useState } from "react"
import { toast } from "sonner"
import { displayName, MemberAvatar } from "./member"
import { EmojiPane } from "./StickerPicker"

const MAX = 2 * 1024 * 1024

export function AvatarEditor({ m, onSaved }: { m: Member; onSaved: (m: Member) => void }) {
  const { members, refreshMembers } = useHub()
  const { list } = useStickers()
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const taken = new Map(
    Object.values(members)
      .filter((x) => x.color && x.name !== m.name)
      .map((x) => [x.color as string, displayName(x)]),
  )

  const run = async (fn: () => Promise<Member>, ok?: string) => {
    setBusy(true)
    try {
      const r = await fn()
      onSaved(r)
      refreshMembers()
      if (ok) toast.success(ok)
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  const setAvatar = (avatar: string) => run(() => api.updateMember(m.name, { avatar }))
  const setColor = (color: string) => run(() => api.updateMember(m.name, { color }))
  const upload = (f: File | undefined) => {
    if (!f) return
    if (f.size > MAX) return toast.error("Fayl 2 MB dan katta")
    if (!/^image\/(gif|png|webp|jpeg)$/.test(f.type)) return toast.error("Faqat GIF, PNG, WebP yoki JPEG")
    run(() => api.uploadAvatar(m.name, f), "Avatar yangilandi")
  }

  return (
    <section className="space-y-4 rounded-xl border p-4">
      <div className="flex items-center gap-4">
        <MemberAvatar name={m.name} kind={m.kind} avatar={m.avatar ?? null} color={m.color ?? colorOf(members, m.owner)} className="size-16" emojiClassName="text-4xl" />
        <div className="min-w-0 space-y-1">
          <div className={cn("text-lg font-semibold", m.color && "member-color")} style={nameStyle(m.color)}>
            {displayName(m)}
          </div>
          <p className="text-xs text-muted-foreground">Chatda, tasklarda va ro'yxatlarda shunday ko'rinasiz.</p>
          {m.avatar && (
            <Button size="xs" variant="ghost" className="-ml-2 text-muted-foreground" disabled={busy} onClick={() => setAvatar("")}>
              <Trash2 /> Avatarni olib tashlash
            </Button>
          )}
        </div>
      </div>

      <Tabs defaultValue="emoji" className="gap-2">
        <TabsList className="h-8">
          <TabsTrigger value="emoji" className="px-3 text-xs">
            Emoji
          </TabsTrigger>
          <TabsTrigger value="sticker" className="px-3 text-xs">
            Stiker
          </TabsTrigger>
          <TabsTrigger value="upload" className="px-3 text-xs">
            Rasm / GIF
          </TabsTrigger>
        </TabsList>
        <TabsContent value="emoji" className="overflow-hidden rounded-lg border">
          <EmojiPane onPick={(e) => setAvatar("emoji:" + e)} />
        </TabsContent>
        <TabsContent value="sticker">
          {list.length === 0 ? (
            <p className="rounded-lg bg-muted/50 px-3 py-3 text-sm text-muted-foreground">Stikerlar yo'q. Yozish maydonidagi 🙂 → Stikerlar orqali qo'shing.</p>
          ) : (
            <div className="grid max-h-64 grid-cols-6 gap-1.5 overflow-y-auto rounded-lg border p-2">
              {list.map((s) => (
                <button
                  key={s.name}
                  disabled={busy}
                  title={s.title ?? s.name}
                  onClick={() => setAvatar("sticker:" + s.name)}
                  className={cn("flex aspect-square items-center justify-center rounded-lg p-1 hover:bg-muted", m.avatar?.startsWith(`st:${s.name}.`) && "bg-muted ring-2 ring-ring/50")}
                >
                  <img src={s.url} alt={s.title ?? s.name} loading="lazy" className="max-h-full max-w-full" />
                </button>
              ))}
            </div>
          )}
        </TabsContent>
        <TabsContent value="upload" className="space-y-2">
          <button
            onClick={() => fileRef.current?.click()}
            disabled={busy}
            className="flex w-full flex-col items-center gap-1.5 rounded-lg border border-dashed px-3 py-6 text-sm text-muted-foreground hover:bg-muted/50"
          >
            <ImageUp className="size-6" />
            Rasm yoki GIF tanlang (PNG, JPEG, WebP, GIF — 2 MB gacha)
          </button>
          <input ref={fileRef} type="file" accept="image/gif,image/png,image/webp,image/jpeg" hidden onChange={(e) => (upload(e.target.files?.[0]), (e.target.value = ""))} />
          <p className="text-xs leading-relaxed text-muted-foreground">
            <b>Memoji:</b> iPhone'da Xabarlar → Memoji stikerini bosib turib "Nusxalash" yoki saqlash, Mac'da Memoji'ni rasm (PNG) qilib
            saqlab shu yerga yuklang. Animatsiyali avatar uchun GIF yoki WebP.
          </p>
        </TabsContent>
      </Tabs>

      <div className="space-y-2">
        <div className="text-sm font-medium">Profil rangi</div>
        {m.kind === "agent" && m.owner && !m.color && (
          <p className="text-xs text-muted-foreground">Rang tanlanmagan — egasining ({m.owner}) rangi ishlatiladi, agent uniki ekani ko'rinib turadi.</p>
        )}
        <p className="text-xs leading-relaxed text-muted-foreground">
          Rang avatar fonida va chatdagi ismingizda ishlatiladi — kim yozganini bir qarashda ajratish uchun. Har kimning rangi
          boshqacha (band ranglar o'chiq). Matn doim o'qiladi: yorug' fonda rangning to'q, qorong'ida och tusi olinadi.
        </p>
        <div className="flex flex-wrap gap-2">
          {Object.entries(COLORS).map(([key, c]) => {
            const owner = taken.get(key)
            const active = m.color === key
            return (
              <button
                key={key}
                disabled={busy || !!owner}
                onClick={() => setColor(active ? "" : key)}
                title={owner ? `${c.label} — band: ${owner}` : active ? `${c.label} (bosing — olib tashlash)` : c.label}
                className={cn(
                  "relative flex size-8 items-center justify-center rounded-full transition-transform hover:scale-110 disabled:cursor-not-allowed disabled:opacity-25 disabled:hover:scale-100",
                  active && "ring-2 ring-foreground ring-offset-2 ring-offset-background",
                )}
                style={{ background: c.bg }}
              >
                {active && <Check className="size-4 text-white" />}
                {owner && <span className="absolute h-0.5 w-9 rotate-45 rounded bg-foreground/70" />}
              </button>
            )
          })}
        </div>
      </div>
    </section>
  )
}
