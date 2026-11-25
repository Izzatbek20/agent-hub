import { memo } from "react"
import ReactMarkdown from "react-markdown"
import rehypeHighlight from "rehype-highlight"
import remarkGfm from "remark-gfm"

// Xom HTML render qilinmaydi (rehype-raw ishlatilmaydi) — XSS himoyasi.
const MENTION = /(^|[^\w@/`])@([a-z0-9][a-z0-9_-]{0,63})/g

function withMentions(text: string) {
  // @nom → **@nom** ko'rinishidagi link sifatida belgilash (kod bloklaridan tashqarida)
  const parts = text.split(/(```[\s\S]*?```|`[^`\n]*`)/g)
  return parts
    .map((p, i) => (i % 2 ? p : p.replace(MENTION, (_, pre, name) => `${pre}[@${name}](mention:${name})`)))
    .join("")
}

export const Markdown = memo(function Markdown({ text }: { text: string }) {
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
        {withMentions(text)}
      </ReactMarkdown>
    </div>
  )
})
