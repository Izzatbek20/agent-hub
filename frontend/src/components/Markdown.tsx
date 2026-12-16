import { NamesCtx } from "@/lib/hub"
import { onlyEmoji, onlyStickers, STICKER_RX, useStickers } from "@/lib/stickers"
import type { Sticker } from "@/lib/api"
import { cn } from "@/lib/utils"
import { memo, useContext, useMemo, useState } from "react"
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { Copy, Maximize2 } from "lucide-react"
import { toast } from "sonner"
import ReactMarkdown from "react-markdown"
import rehypeHighlight from "rehype-highlight"
import remarkGfm from "remark-gfm"

// Xom HTML render qilinmaydi (rehype-raw ishlatilmaydi) — XSS himoyasi.
const MENTION = /(^|[^\w@/`])@([a-z0-9][a-z0-9_-]{0,63})/g
// task#12, task#12/back — bosilsa task ochiladi (TaskParts.tsx "ah:task-open-id" ni tinglaydi)
const TASK_REF = /(^|[^\w/`[])(task ?#(\d{1,9})(?:[/:](?:back|front)(?:end)?)?)/gi

function withMentions(text: string, known: Set<string>) {
  // @nom → mention belgisi (kod bloklaridan tashqarida). Faqat haqiqiy a'zolar — "@nima" kabi oddiy so'zlar emas.
  const parts = text.split(/(```[\s\S]*?```|`[^`\n]*`)/g)
  return parts
    .map((p, i) =>
      i % 2
        ? p
        : p
            .replace(MENTION, (all, pre, name) => (known.has(name) ? `${pre}[@${name}](mention:${name})` : all))
            .replace(STICKER_RX, (_, name) => `![${name}](sticker:${name})`)
            .replace(TASK_REF, (_, pre, ref, id) => `${pre}[${ref}](task:${id})`),
    )
    .join("")
}

/** [:nom:] → rasm. Noma'lum (o'chirilgan) stiker — matn bo'lib qoladi. */
function StickerImg({ name, big }: { name: string; big: boolean }) {
  const { byName, loaded } = useStickers()
  const s = byName[name]
  if (!s) return loaded ? <code>[:{name}:]</code> : <span className={cn("inline-block align-middle", big ? "size-28" : "size-7")} />
  return <StickerView s={s} big={big} />
}

/** Stiker bosilsa — katta oynada (ma'nosi, nomi, nusxalash). */
function StickerView({ s, big }: { s: Sticker; big: boolean }) {
  const [open, setOpen] = useState(false)
  const code = `[:${s.name}:]`
  return (
    <>
      <span className="group/st relative inline-block align-middle">
        <img
          src={s.url}
          alt={code}
          title={(s.title ? `${s.title} · ${code}` : code) + " — kattalashtirish uchun bosing"}
          loading="lazy"
          draggable={false}
          onClick={() => setOpen(true)}
          className={cn("block cursor-zoom-in object-contain", big ? "size-28" : "size-7")}
        />
        {big && (
          // katta stikerda o'ng yuqori burchakda kattalashtirish tugmasi (sichqoncha kelganda; telefonda doim xira)
          <button
            type="button"
            onClick={() => setOpen(true)}
            aria-label="Kattalashtirish"
            title="Kattalashtirish"
            className="absolute top-0 right-0 flex size-6 items-center justify-center rounded-md border bg-background/90 text-muted-foreground opacity-40 shadow-sm transition-opacity group-hover/st:opacity-100 hover:text-foreground focus-visible:opacity-100 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover/st:opacity-100 [@media(hover:hover)]:focus-visible:opacity-100"
          >
            <Maximize2 className="size-3.5" />
          </button>
        )}
      </span>
      {open && (
        <Dialog open onOpenChange={setOpen}>
          <DialogContent className="justify-items-center gap-3 sm:max-w-md">
            <img src={s.url} alt={code} draggable={false} className="size-72 max-w-full object-contain sm:size-80" />
            <div className="text-center">
              <DialogTitle>{s.title || s.name}</DialogTitle>
              <DialogDescription>
                <code>{code}</code>
                {s.pack === "noto" ? " · Noto Animated Emoji (CC BY 4.0)" : s.created_by ? ` · yukladi: ${s.created_by}` : ""}
              </DialogDescription>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => navigator.clipboard?.writeText(code).then(() => toast.success("Nusxalandi: " + code))}
            >
              <Copy /> Kodini nusxalash
            </Button>
          </DialogContent>
        </Dialog>
      )}
    </>
  )
}

export const Markdown = memo(function Markdown({ text }: { text: string }) {
  const names = useContext(NamesCtx)
  const known = useMemo(() => new Set(names.split(" ")), [names])
  const big = onlyStickers(text)
  return (
    <div className={cn("md", onlyEmoji(text) && "text-4xl leading-tight")}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        urlTransform={(url) => (/^(https?:|mailto:|mention:|sticker:|task:|#)/i.test(url) ? url : "")}
        components={{
          img: ({ src, alt }) =>
            typeof src === "string" && src.startsWith("sticker:") ? (
              <StickerImg name={src.slice(8)} big={big} />
            ) : (
              <img src={typeof src === "string" ? src : undefined} alt={alt} />
            ),
          a: ({ href, children }) =>
            href?.startsWith("mention:") ? (
              <span className="mention">{children}</span>
            ) : href?.startsWith("task:") ? (
              <button
                type="button"
                className="rounded bg-primary/10 px-1 font-mono text-[0.9em] text-primary hover:bg-primary/20"
                onClick={(e) => {
                  e.stopPropagation()
                  window.dispatchEvent(new CustomEvent("ah:task-open-id", { detail: Number(href.slice(5)) }))
                }}
              >
                {children}
              </button>
            ) : (
              <a href={href} target="_blank" rel="noreferrer noopener">
                {children}
              </a>
            ),
        }}
      >
        {withMentions(text, known)}
      </ReactMarkdown>
    </div>
  )
})
