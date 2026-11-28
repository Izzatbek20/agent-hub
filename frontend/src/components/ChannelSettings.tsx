import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { api, type ChannelInfo } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { Archive, ArchiveRestore, Eraser, FolderPen, Pencil, Trash2 } from "lucide-react"
import { useEffect, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { confirmAction } from "./Confirm"

const slugify = (s: string) => s.toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+/, "").slice(0, 64)

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block space-y-1.5">
      <span className="text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="block text-xs text-muted-foreground">{hint}</span>}
    </label>
  )
}

// ---------------------------------------------------------------- amallar (panel, sidebar va o'ng tugma menyusi uchun umumiy)
type ChanRef = { addr: string; project: string; slug: string; topic?: string | null; archived?: boolean }
type ProjRef = { slug: string; name: string; about?: string | null }
type Edit = { kind: "channel"; c: ChanRef } | { kind: "project"; p: ProjRef; chan?: string }

/** Tahrirlash oynasini ochish (EditHost App'da bir marta joylanadi). */
export const editChannel = (c: ChanRef) => window.dispatchEvent(new CustomEvent<Edit>("ah:edit", { detail: { kind: "channel", c } }))
export const editProject = (p: ProjRef, chan?: string) =>
  window.dispatchEvent(new CustomEvent<Edit>("ah:edit", { detail: { kind: "project", p, chan } }))

export const toggleArchive = (c: ChanRef) =>
  api
    .archiveChannel(c.addr, !c.archived)
    .then(() => toast.success(c.archived ? "Kanal arxivdan chiqarildi" : "Kanal arxivlandi — xabarlar saqlanadi, yozib bo'lmaydi"))
    .catch((e) => toast.error(e.message))

export const clearChannel = (c: ChanRef) =>
  confirmAction({
    title: `#${c.addr} tozalansinmi?`,
    description: "Kanaldagi barcha xabarlar va suhbatlar hamma uchun o'chadi. Kanal, a'zolar va xulosa qoladi.",
    confirm: "Tozalash",
    destructive: true,
    typeToConfirm: c.slug,
    action: async () => {
      const r = await api.clearChannel(c.addr)
      toast.success(`${r.deleted} ta xabar o'chirildi`)
    },
  })

export const deleteChannel = (c: ChanRef) =>
  confirmAction({
    title: `#${c.addr} kanali o'chirilsinmi?`,
    description: "Kanal barcha xabarlari bilan butunlay o'chadi. Agentlar bu manzilga endi yoza olmaydi.",
    confirm: "Kanalni o'chirish",
    destructive: true,
    typeToConfirm: c.slug,
    action: async () => {
      await api.deleteChannel(c.addr)
      toast.success("Kanal o'chirildi")
    },
  })

export const deleteProject = (p: ProjRef) =>
  confirmAction({
    title: `"${p.name}" projecti o'chirilsinmi?`,
    description: "Project ichidagi BARCHA kanallar va xabarlar butunlay o'chadi.",
    confirm: "Projectni o'chirish",
    destructive: true,
    typeToConfirm: p.slug,
    action: async () => {
      await api.deleteProject(p.slug)
      toast.success("Project o'chirildi")
    },
  })

/** Kanal/project tahrirlash oynasi — App'da bir marta. */
export function EditHost() {
  const { refreshTree, setCurrent, current } = useHub()
  const [edit, setEdit] = useState<Edit | null>(null)
  const [slug, setSlug] = useState("")
  const [topic, setTopic] = useState("")
  const [name, setName] = useState("")
  const [about, setAbout] = useState("")
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<Edit>).detail
      if (d.kind === "channel") {
        setSlug(d.c.slug)
        setTopic(d.c.topic ?? "")
      } else {
        setSlug(d.p.slug)
        setName(d.p.name)
        setAbout(d.p.about ?? "")
      }
      setEdit(d)
    }
    window.addEventListener("ah:edit", on)
    return () => window.removeEventListener("ah:edit", on)
  }, [])

  const isDm = edit?.kind === "project" && edit.p.slug === "dm"
  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!edit) return
    setBusy(true)
    try {
      if (edit.kind === "channel") {
        const r = await api.updateChannel(edit.c.addr, { slug, topic })
        await refreshTree()
        if (current === edit.c.addr) setCurrent(r.addr)
      } else {
        const r = await api.updateProject(edit.p.slug, { slug, name, about })
        await refreshTree()
        if (current?.startsWith(`${edit.p.slug}/`)) setCurrent(`${r.slug}/${current.slice(edit.p.slug.length + 1)}`)
      }
      toast.success("Saqlandi")
      setEdit(null)
    } catch (err: any) {
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={!!edit} onOpenChange={(o) => !o && setEdit(null)}>
      <DialogContent>
        {edit && (
          <form onSubmit={save} className="space-y-4">
            <DialogHeader>
              <DialogTitle>{edit.kind === "channel" ? "Kanalni tahrirlash" : "Projectni tahrirlash"}</DialogTitle>
              <DialogDescription>
                Slug o'zgarsa manzil ham o'zgaradi — agentlar eski nom bilan yozsa topa olmaydi, ularga yangi manzilni ayting.
              </DialogDescription>
            </DialogHeader>
            {edit.kind === "channel" ? (
              <>
                <Field label="Kanal slug" hint={`Manzil: ${edit.c.project}/${slug || "…"}`}>
                  <Input value={slug} onChange={(e) => setSlug(slugify(e.target.value))} autoFocus />
                </Field>
                <Field label="Mavzu (1 qator)">
                  <Input value={topic} onChange={(e) => setTopic(e.target.value)} maxLength={255} />
                </Field>
              </>
            ) : (
              <>
                <Field label="Nomi">
                  <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={128} autoFocus />
                </Field>
                <Field label="Slug" hint={isDm ? "'dm' slug'ini o'zgartirib bo'lmaydi" : `Manzil: ${slug || "…"}/kanal`}>
                  <Input value={slug} disabled={isDm} onChange={(e) => setSlug(slugify(e.target.value))} />
                </Field>
                <Field label="Qisqacha">
                  <Textarea value={about} onChange={(e) => setAbout(e.target.value)} rows={2} />
                </Field>
              </>
            )}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setEdit(null)}>
                Bekor qilish
              </Button>
              <Button type="submit" disabled={busy || !slug}>
                Saqlash
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}

/** Kanal ma'lumoti panelidagi "Sozlamalar" bo'limi. */
export function ChannelSettings({ info }: { info: ChannelInfo }) {
  const proj = { slug: info.project, name: info.project_name, about: info.project_about }
  const { tree } = useHub()
  const canDelete = tree.find((p) => p.slug === info.project)?.can_delete
  return (
    <div>
      <div className="mb-2 text-sm font-semibold">Sozlamalar</div>
      <div className="grid grid-cols-2 gap-1.5">
        <Button size="sm" variant="outline" className="justify-start" onClick={() => editChannel(info)}>
          <Pencil /> Kanal
        </Button>
        <Button size="sm" variant="outline" className="justify-start" onClick={() => editProject(proj)}>
          <FolderPen /> Project
        </Button>
        <Button size="sm" variant="outline" className="justify-start" onClick={() => toggleArchive(info)}>
          {info.archived ? <ArchiveRestore /> : <Archive />} {info.archived ? "Arxivdan chiqarish" : "Arxivlash"}
        </Button>
        <Button size="sm" variant="outline" className="justify-start text-orange-600 dark:text-orange-400" onClick={() => clearChannel(info)}>
          <Eraser /> Tozalash
        </Button>
        <Button size="sm" variant="outline" className="justify-start text-red-600 dark:text-red-400" onClick={() => deleteChannel(info)}>
          <Trash2 /> Kanalni o'chirish
        </Button>
        {canDelete && (
          <Button size="sm" variant="ghost" className="col-span-2 justify-start text-red-600 dark:text-red-400" onClick={() => deleteProject(proj)}>
            <Trash2 /> Butun projectni o'chirish
          </Button>
        )}
      </div>
    </div>
  )
}
