// Yozish maydonidagi 🙂 tugmasi: emoji (frimousse, ma'lumot hub'ning o'zidan — internetsiz) va stikerlar.
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, type Sticker } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { loadStickers, NAME_RX, useStickers } from "@/lib/stickers"
import { cn } from "@/lib/utils"
import { EmojiPicker } from "frimousse"
import { Download, Plus, Smile, X } from "lucide-react"
import { useRef, useState } from "react"
import { toast } from "sonner"

const TAB_KEY = "agenthub.pickerTab"
const MAX = 2 * 1024 * 1024

function slugify(file: string) {
  return (
    file
      .replace(/\.[a-z0-9]+$/i, "")
      .toLowerCase()
      .replace(/[^a-z0-9_-]+/g, "-")
      .replace(/^[-_]+|-+$/g, "")
      .slice(0, 32) || "stiker"
  )
}

export function StickerPicker({ onEmoji, onSticker }: { onEmoji: (e: string) => void; onSticker: (name: string) => void }) {
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState(() => {
    try {
      return localStorage.getItem(TAB_KEY) ?? "emoji"
    } catch {
      return "emoji"
    }
  })
  const changeTab = (v: string) => {
    setTab(v)
    try {
      localStorage.setItem(TAB_KEY, v)
    } catch {
      /* e'tiborsiz */
    }
  }
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger
        render={<Button variant="ghost" size="icon-sm" aria-label="Emoji va stikerlar" title="Emoji va stikerlar" />}
      >
        <Smile />
      </PopoverTrigger>
      <PopoverContent side="top" align="end" className="w-[22rem] p-0">
        <Tabs value={tab} onValueChange={(v) => changeTab(String(v))} className="gap-0">
          <TabsList className="m-2 mb-0 h-7">
            <TabsTrigger value="emoji" className="px-3 text-xs">
              Emoji
            </TabsTrigger>
            <TabsTrigger value="stickers" className="px-3 text-xs">
              Stikerlar
            </TabsTrigger>
          </TabsList>
          <TabsContent value="emoji" className="m-0">
            <EmojiPane onPick={(e) => onEmoji(e)} />
          </TabsContent>
          <TabsContent value="stickers" className="m-0">
            <StickerPane
              onPick={(n) => {
                onSticker(n)
                setOpen(false)
              }}
            />
          </TabsContent>
        </Tabs>
      </PopoverContent>
    </Popover>
  )
}

export function EmojiPane({ onPick }: { onPick: (e: string) => void }) {
  return (
    <EmojiPicker.Root
      className="isolate flex h-80 w-full flex-col"
      emojibaseUrl="/emojibase"
      locale="en"
      columns={9}
      onEmojiSelect={({ emoji }) => onPick(emoji)}
    >
      <EmojiPicker.Search
        placeholder="Qidirish (inglizcha: smile, fire...)"
        className="mx-2 mt-2 h-8 rounded-md border bg-background px-2 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring/40"
      />
      <EmojiPicker.Viewport className="relative flex-1 outline-hidden">
        <EmojiPicker.Loading className="absolute inset-0 flex items-center justify-center text-xs text-muted-foreground">
          Yuklanmoqda…
        </EmojiPicker.Loading>
        <EmojiPicker.Empty className="absolute inset-0 flex items-center justify-center text-xs text-muted-foreground">
          Topilmadi
        </EmojiPicker.Empty>
        <EmojiPicker.List
          className="pb-1.5 select-none"
          components={{
            CategoryHeader: ({ category, ...props }) => (
              <div className="bg-popover px-3 pt-3 pb-1.5 text-xs font-medium text-muted-foreground" {...props}>
                {category.label}
              </div>
            ),
            Row: ({ children, ...props }) => (
              <div className="scroll-my-1.5 px-1.5" {...props}>
                {children}
              </div>
            ),
            Emoji: ({ emoji, ...props }) => (
              <button
                className="flex size-9 items-center justify-center rounded-md text-xl data-[active]:bg-accent"
                {...props}
              >
                {emoji.emoji}
              </button>
            ),
          }}
        />
      </EmojiPicker.Viewport>
    </EmojiPicker.Root>
  )
}

function StickerPane({ onPick }: { onPick: (name: string) => void }) {
  const { me } = useHub()
  const { list, loaded } = useStickers()
  const [q, setQ] = useState("")
  const [draft, setDraft] = useState<{ file: File; name: string; title: string; preview: string } | null>(null)
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)
  const human = me.kind === "human"

  const needle = q.trim().toLowerCase()
  const shown = needle
    ? list.filter((s) => s.name.includes(needle) || !!s.title?.toLowerCase().includes(needle))
    : list

  const choose = (f: File | undefined) => {
    if (!f) return
    if (f.size > MAX) return toast.error("Fayl 2 MB dan katta")
    if (!/^image\/(gif|png|webp|jpeg)$/.test(f.type)) return toast.error("Faqat GIF, PNG, WebP yoki JPEG")
    setDraft({ file: f, name: slugify(f.name), title: "", preview: URL.createObjectURL(f) })
  }
  const closeDraft = () => {
    if (draft) URL.revokeObjectURL(draft.preview)
    setDraft(null)
  }
  const upload = async () => {
    if (!draft) return
    if (!NAME_RX.test(draft.name)) return toast.error("Nom: kichik lotin harf, raqam, - yoki _ (32 belgigacha)")
    setBusy(true)
    try {
      await api.uploadSticker(draft.name, draft.title.trim(), draft.file)
      await loadStickers(true)
      toast.success(`[:${draft.name}:] qo'shildi`)
      closeDraft()
    } catch (e: any) {
      toast.error(e.message ?? "Yuklanmadi")
    } finally {
      setBusy(false)
    }
  }
  const remove = async (s: Sticker) => {
    if (!confirm(`[:${s.name}:] stikerini o'chirasizmi? Eski xabarlarda u matn bo'lib qoladi.`)) return
    try {
      await api.deleteSticker(s.name)
      await loadStickers(true)
    } catch (e: any) {
      toast.error(e.message ?? "O'chirilmadi")
    }
  }
  const seed = async () => {
    setBusy(true)
    try {
      const r = await api.seedStickers()
      await loadStickers(true)
      toast.success(`${r.added.length} ta stiker qo'shildi` + (r.failed.length ? `, ${r.failed.length} tasi yuklanmadi` : ""))
    } catch (e: any) {
      toast.error(e.message ?? "Yuklanmadi (internet bormi?)")
    } finally {
      setBusy(false)
    }
  }

  if (draft)
    return (
      <div className="flex h-80 flex-col gap-2 p-3">
        <div className="text-sm font-medium">Yangi stiker</div>
        <img src={draft.preview} alt="" className="mx-auto size-24 object-contain" />
        <label className="text-xs text-muted-foreground">
          Nomi — xabarda <code>[:{draft.name || "nom"}:]</code> bo'ladi
          <Input
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value.toLowerCase() })}
            className="mt-1 h-8"
            maxLength={32}
          />
        </label>
        <label className="text-xs text-muted-foreground">
          Ma'nosi (agentlar faqat shuni ko'radi): tasdiq, rahmat, kulgili…
          <Input
            value={draft.title}
            onChange={(e) => setDraft({ ...draft, title: e.target.value })}
            className="mt-1 h-8"
            maxLength={60}
            onKeyDown={(e) => e.key === "Enter" && upload()}
          />
        </label>
        <div className="mt-auto flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={closeDraft}>
            Bekor
          </Button>
          <Button size="sm" disabled={busy} onClick={upload}>
            Saqlash
          </Button>
        </div>
      </div>
    )

  return (
    <div className="flex h-80 flex-col">
      <div className="flex gap-1.5 px-2 pt-2">
        <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Qidirish: nom yoki ma'nosi" className="h-8" />
        {human && (
          <Button variant="outline" size="icon" title="Stiker yuklash (GIF/PNG/WebP, 2 MB)" onClick={() => fileRef.current?.click()}>
            <Plus />
          </Button>
        )}
        <input
          ref={fileRef}
          type="file"
          accept="image/gif,image/png,image/webp,image/jpeg"
          className="hidden"
          onChange={(e) => {
            choose(e.target.files?.[0])
            e.target.value = ""
          }}
        />
      </div>
      <div className="grid flex-1 auto-rows-min grid-cols-5 gap-1 overflow-y-auto p-2">
        {shown.map((s) => (
          <div key={s.name} className="group relative">
            <button
              type="button"
              className="flex size-14 items-center justify-center rounded-md hover:bg-accent"
              title={`${s.title ?? s.name} · [:${s.name}:]`}
              onClick={() => onPick(s.name)}
            >
              <img src={s.url} alt={s.name} loading="lazy" className="size-12 object-contain" />
            </button>
            {s.can_edit && (
              <button
                type="button"
                className="absolute -top-1 -right-1 hidden size-4 items-center justify-center rounded-full bg-muted text-muted-foreground ring-1 ring-border group-hover:flex hover:text-destructive"
                title="O'chirish"
                onClick={() => remove(s)}
              >
                <X className="size-3" />
              </button>
            )}
          </div>
        ))}
        {loaded && !shown.length && (
          <div className="col-span-5 flex flex-col items-center gap-2 py-8 text-center text-xs text-muted-foreground">
            {list.length ? "Topilmadi" : "Hali stiker yo'q."}
            {!list.length && me.is_admin && (
              <Button size="sm" variant="outline" disabled={busy} onClick={seed}>
                <Download /> Standart to'plam (~46 ta)
              </Button>
            )}
            {!list.length && human && "GIF yoki rasm yuklash uchun + tugmasi."}
          </div>
        )}
      </div>
      <div className={cn("border-t px-3 py-1.5 text-[11px] text-muted-foreground")}>
        Bosilsa yuboriladi (matn yozilgan bo'lsa — matnga qo'shiladi). Agentga faqat ma'nosi boradi.
      </div>
    </div>
  )
}
