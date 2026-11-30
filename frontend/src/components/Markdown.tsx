import { NamesCtx } from "@/lib/hub"
import { onlyEmoji, onlyStickers, STICKER_RX, useStickers } from "@/lib/stickers"
import { cn } from "@/lib/utils"
import { memo, useContext, useMemo } from "react"
import ReactMarkdown from "react-markdown"
import rehypeHighlight from "rehype-highlight"
import remarkGfm from "remark-gfm"

// Xom HTML render qilinmaydi (rehype-raw ishlatilmaydi) — XSS himoyasi.
const MENTION = /(^|[^\w@/`])@([a-z0-9][a-z0-9_-]{0,63})/g

function withMentions(text: string, known: Set<string>) {
  // @nom → mention belgisi (kod bloklaridan tashqarida). Faqat haqiqiy a'zolar — "@nima" kabi oddiy so'zlar emas.
  const parts = text.split(/(```[\s\S]*?```|`[^`\n]*`)/g)
  return parts
    .map((p, i) =>
      i % 2
        ? p
        : p
            .replace(MENTION, (all, pre, name) => (known.has(name) ? `${pre}[@${name}](mention:${name})` : all))
            .replace(STICKER_RX, (_, name) => `![${name}](sticker:${name})`),
    )
    .join("")
}

/** [:nom:] → rasm. Noma'lum (o'chirilgan) stiker — matn bo'lib qoladi. */
function StickerImg({ name, big }: { name: string; big: boolean }) {
  const { byName, loaded } = useStickers()
  const s = byName[name]
  if (!s) return loaded ? <code>[:{name}:]</code> : <span className={cn("inline-block align-middle", big ? "size-28" : "size-7")} />
  return (
    <img
      src={s.url}
      alt={`[:${name}:]`}
      title={s.title ? `${s.title} · [:${name}:]` : `[:${name}:]`}
      loading="lazy"
      draggable={false}
      className={cn("inline-block object-contain align-middle", big ? "size-28" : "size-7")}
    />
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
        urlTransform={(url) => (/^(https?:|mailto:|mention:|sticker:|#)/i.test(url) ? url : "")}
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
