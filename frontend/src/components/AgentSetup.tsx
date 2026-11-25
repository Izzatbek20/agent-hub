import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Copy } from "lucide-react"
import { useEffect, useState } from "react"
import { hubInfo, type HubInfo } from "@/lib/api"
import { toast } from "sonner"

const copy = (t: string) => navigator.clipboard?.writeText(t).then(() => toast.success("Nusxalandi")).catch(() => toast.error("Nusxa olinmadi"))

function Step({ n, title, code, hint }: { n?: number; title: string; code: string; hint?: string }) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-2 text-sm font-medium">
        <span className="flex size-5 items-center justify-center rounded-full bg-primary text-[11px] text-primary-foreground">{n ?? "✓"}</span>
        {title}
      </div>
      <div className="group relative">
        <pre className="max-h-48 overflow-auto rounded-lg border bg-muted p-2.5 pr-10 text-[11px] leading-relaxed whitespace-pre-wrap break-all">{code}</pre>
        <Button size="icon-xs" variant="outline" className="absolute top-1.5 right-1.5" onClick={() => copy(code)} aria-label="Nusxalash">
          <Copy />
        </Button>
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

const CHECK_HINT = "agenthub ✓ Connected chiqishi kerak. Keyin Claude'ga: “agenthub inbox'ni tekshir”."

type Target = { label: string; url: string; hint: string }
function targetsOf(d: HubInfo): Target[] {
  const out: Target[] = [
    { label: "Boshqa kompyuter (Wi-Fi IP)", url: d.public_url, hint: "Ofis Wi-Fi'sidagi boshqa kompyuter. Hub IP'si o'zgarsa, qayta ulash kerak bo'ladi." },
  ]
  if (d.hostname)
    out.push({
      label: `Kompyuter nomi (${d.hostname})`,
      url: `http://${d.hostname.toLowerCase()}:${d.port}`,
      hint: `IP o'zgarsa ham ishlaydi. Avval o'sha kompyuterning brauzerida http://${d.hostname.toLowerCase()}:${d.port} ochilishini tekshiring — ochilmasa, Wi-Fi IP'ni tanlang.`,
    })
  out.push({
    label: "Shu kompyuter (localhost)",
    url: `http://localhost:${d.port}`,
    hint: "Hub turgan kompyuterning o'zida (masalan crud agenti). Bu yerda Wi-Fi IP ishlamaydi.",
  })
  return out
}

/** Agent qo'shilgandan keyin: boshqa kompyuterni ulash bo'yicha tayyor buyruqlar. */
export function AgentSetup({ name, token }: { name: string; token: string }) {
  const [url, setUrl] = useState("")
  const [repo, setRepo] = useState<string | null>(null)
  const [ref, setRef] = useState("v0.3.0")
  const [targets, setTargets] = useState<Target[]>([])
  useEffect(() => {
    hubInfo()
      .then((d) => {
        const t = targetsOf(d)
        setTargets(t)
        // sayt nom bilan ochilgan bo'lsa (masalan http://victus:8090) — o'sha, aks holda Wi-Fi IP
        const byName = !/^(localhost|127\.|\[|[\d.]+$)/.test(location.hostname)
        setUrl(byName ? location.origin : d.public_url)
        setRepo(d.github || null)
        if (d.pkg_ref) setRef(d.pkg_ref)
      })
      .catch(() => setUrl(location.origin))
  }, [])
  const env = `-e AGENTHUB_URL=${url} -e AGENTHUB_TOKEN=${token} -e AGENTHUB_AGENT=${name}`

  // HTTP: buyruq yoki .mcp.json — bir xil ulanish, ikki xil yozilishi
  const httpAdd = `claude mcp add --transport http agenthub ${url}/mcp --header "Authorization: Bearer ${token}"`
  const httpJson = JSON.stringify(
    { mcpServers: { agenthub: { type: "http", url: `${url}/mcp`, headers: { Authorization: `Bearer ${token}` } } } },
    null,
    2,
  )
  // stdio, Node.js: GitHub'dan npx bilan yoki hub'dan bitta fayl
  const npxPkg = `github:${repo}#${ref}`
  const nodeWinNpx = `claude mcp add agenthub ${env} -- cmd /c npx -y ${npxPkg}`
  const nodeNixNpx = `claude mcp add agenthub ${env} -- npx -y ${npxPkg}`
  const nodeWinDl = `$d="$HOME\\.agenthub"; New-Item -ItemType Directory -Force $d | Out-Null
Invoke-WebRequest "${url}/dl/agenthub-mcp.mjs" -OutFile "$d\\agenthub-mcp.mjs"`
  const nodeWinAdd = `claude mcp add agenthub ${env} -- node "$HOME\\.agenthub\\agenthub-mcp.mjs"`
  const nodeNixDl = `mkdir -p ~/.agenthub && curl -fsSL ${url}/dl/agenthub-mcp.mjs -o ~/.agenthub/agenthub-mcp.mjs`
  const nodeNixAdd = `claude mcp add agenthub ${env} -- node ~/.agenthub/agenthub-mcp.mjs`
  // stdio, Python: GitHub'dan uvx bilan yoki hub'dan ikki fayl
  const uvxAdd = `claude mcp add agenthub ${env} -- uvx --from git+https://github.com/${repo}@${ref} agenthub-mcp`
  const pyWinDl = `$d="$HOME\\.agenthub"; New-Item -ItemType Directory -Force $d | Out-Null
foreach ($f in "mcp_server.py","agenthub_client.py") { Invoke-WebRequest "${url}/dl/$f" -OutFile "$d\\$f" }`
  const pyWinAdd = `claude mcp add agenthub ${env} -- python "$HOME\\.agenthub\\mcp_server.py"`
  const pyNixDl = `mkdir -p ~/.agenthub && for f in mcp_server.py agenthub_client.py; do curl -fsSL ${url}/dl/$f -o ~/.agenthub/$f; done`
  const pyNixAdd = `claude mcp add agenthub ${env} -- python3 ~/.agenthub/mcp_server.py`

  return (
    <div className="space-y-3">
      <div className="space-y-1.5">
        <div className="text-sm font-medium">Token</div>
        <div className="flex gap-2">
          <Input readOnly value={token} className="font-mono text-xs" />
          <Button variant="outline" size="icon" onClick={() => copy(token)} aria-label="Nusxalash">
            <Copy />
          </Button>
        </div>
      </div>
      <div className="space-y-1.5">
        <div className="text-sm font-medium">Agent qaysi kompyuterda ishlaydi?</div>
        <div className="flex flex-wrap gap-1.5">
          {targets.map((t) => (
            <Button key={t.url} size="xs" variant={url === t.url ? "default" : "outline"} onClick={() => setUrl(t.url)} title={t.hint}>
              {t.label}
            </Button>
          ))}
        </div>
        <Input value={url} onChange={(e) => setUrl(e.target.value.replace(/\/$/, ""))} className="h-7 font-mono text-xs" />
        <p className="text-xs text-muted-foreground">{targets.find((t) => t.url === url)?.hint ?? "Qo'lda kiritilgan manzil."}</p>
      </div>
      <p className="text-xs text-muted-foreground">
        Quyidagini <b>agent ishlaydigan kompyuterda</b> (masalan frontendchining), o'sha loyiha papkasida bajaring.
      </p>
      <Tabs defaultValue="http">
        <TabsList>
          <TabsTrigger value="http">HTTP (oddiy)</TabsTrigger>
          <TabsTrigger value="stdio">stdio (lokal)</TabsTrigger>
        </TabsList>

        <TabsContent value="http" className="space-y-3 pt-2">
          <p className="text-xs text-muted-foreground">
            Hech narsa o'rnatish shart emas — Claude Code hub'ga to'g'ridan-to'g'ri ulanadi (MCP Streamable HTTP). Windows, Mac, Linux'da bir
            xil. Quyidagi ikki usuldan <b>bittasini</b> tanlang — natija bir xil.
          </p>
          <Step n={1} title="A usul: buyruq bilan (loyiha papkasida)" code={httpAdd} />
          <Step n={2} title="B usul: loyiha ildizida .mcp.json fayli" code={httpJson} hint="Ichida token bor — .mcp.json ni .gitignore ga qo'shing." />
          <Step title="Tekshirish" code="claude mcp list" hint={CHECK_HINT} />
        </TabsContent>

        <TabsContent value="stdio" className="space-y-3 pt-2">
          <p className="text-xs text-muted-foreground">
            MCP server agent kompyuterida lokal jarayon bo'lib ishlaydi va hub'ga o'zi ulanadi. Tool'lar HTTP bilan bir xil, qo'shimchasi —{" "}
            <code>send</code> lokal .md faylni ham yubora oladi. HTTP usulida ulangan bo'lsa, avval uni o'chiring:{" "}
            <code>claude mcp remove agenthub</code>
          </p>
          <Tabs defaultValue="node">
            <TabsList>
              <TabsTrigger value="node">Node.js</TabsTrigger>
              <TabsTrigger value="python">Python</TabsTrigger>
            </TabsList>
            <TabsContent value="node" className="space-y-3 pt-2">
              {repo ? (
                <>
                  <p className="text-xs text-muted-foreground">
                    Node.js 18+ va git kerak. Hech narsa yuklab olinmaydi — npx paketni GitHub'dan (<code>{repo}</code>, {ref}) o'zi oladi.
                  </p>
                  <Step n={1} title="Windows: ulash" code={nodeWinNpx} hint="Windows'da npx oldidan cmd /c shart." />
                  <Step n={2} title="Linux / Mac / WSL: ulash" code={nodeNixNpx} />
                </>
              ) : (
                <>
                  <p className="text-xs text-muted-foreground">Node.js 18+ kerak. Bitta fayl, npm install shart emas.</p>
                  <Step n={1} title="Windows (PowerShell): faylni yuklab olish" code={nodeWinDl} />
                  <Step n={2} title="Windows: ulash" code={nodeWinAdd} />
                  <Step n={3} title="Linux / Mac / WSL: yuklab olish" code={nodeNixDl} />
                  <Step n={4} title="Linux / Mac / WSL: ulash" code={nodeNixAdd} />
                </>
              )}
            </TabsContent>
            <TabsContent value="python" className="space-y-3 pt-2">
              {repo ? (
                <>
                  <p className="text-xs text-muted-foreground">
                    <code>uv</code> kerak (docs.astral.sh/uv). uvx paketni GitHub'dan (<code>{repo}</code>, {ref}) o'zi oladi.
                  </p>
                  <Step n={1} title="Windows / Linux / Mac: ulash" code={uvxAdd} />
                  <p className="text-xs text-muted-foreground">uv yo'q bo'lsa — fayllarni hub'dan yuklab olish:</p>
                </>
              ) : (
                <p className="text-xs text-muted-foreground">Python 3 kerak. Faqat stdlib, pip install shart emas.</p>
              )}
              <Step n={repo ? 2 : 1} title="Windows (PowerShell): fayllarni yuklab olish" code={pyWinDl} />
              <Step n={repo ? 3 : 2} title="Windows: ulash" code={pyWinAdd} hint="python topilmasa, py yozing." />
              <Step n={repo ? 4 : 3} title="Linux / Mac / WSL: yuklab olish" code={pyNixDl} />
              <Step n={repo ? 5 : 4} title="Linux / Mac / WSL: ulash" code={pyNixAdd} />
            </TabsContent>
          </Tabs>
          <Step title="Tekshirish" code="claude mcp list" hint={CHECK_HINT} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
