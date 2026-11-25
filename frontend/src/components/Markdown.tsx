import { NamesCtx } from "@/lib/hub"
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
      i % 2 ? p : p.replace(MENTION, (all, pre, name) => (known.has(name) ? `${pre}[@${name}](mention:${name})` : all)),
    )
    .join("")
}

export const Markdown = memo(function Markdown({ text }: { text: string }) {
  const names = useContext(NamesCtx)
  const known = useMemo(() => new Set(names.split(" ")), [names])
  return (
    <div className="md">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        rehypePlugins={[[rehypeHighlight, { detect: false, ignoreMissing: true }]]}
        urlTransform={(url) => (/^(https?:|mailto:|mention:|#)/i.test(url) ? url : "")}
        components={{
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
