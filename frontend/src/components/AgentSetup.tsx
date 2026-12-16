// "Agent ulash" — agent kompyuterida Claude Code'ni hub'ga ulash bo'yicha qadam-baqadam yo'riqnoma.
// Hammasi GLOBAL (foydalanuvchi qarori): claude mcp add --scope user + avto-javob ~/.claude ga (agenthub-wait.mjs --install).
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { hubInfo, type HubInfo } from "@/lib/api"
import { cn } from "@/lib/utils"
import { ChevronRight, Copy, Monitor, Terminal } from "lucide-react"
import { useEffect, useState, type ReactNode } from "react"
import { toast } from "sonner"

const copy = (t: string) => navigator.clipboard?.writeText(t).then(() => toast.success("Nusxalandi")).catch(() => toast.error("Nusxa olinmadi"))

function Code({ title, code, hint }: { title?: string; code: string; hint?: ReactNode }) {
  return (
    <div className="space-y-1">
      {title && <div className="text-xs font-medium">{title}</div>}
      <div className="relative">
        <pre className="max-h-48 overflow-auto rounded-lg border bg-muted p-2.5 pr-10 text-[11px] leading-relaxed whitespace-pre-wrap break-all">{code}</pre>
        <Button size="icon-xs" variant="outline" className="absolute top-1.5 right-1.5" onClick={() => copy(code)} aria-label="Nusxalash">
          <Copy />
        </Button>
      </div>
      {hint && <p className="text-xs text-muted-foreground">{hint}</p>}
    </div>
  )
}

function Section({ n, title, children }: { n: number; title: string; children: ReactNode }) {
  return (
    <section className="space-y-2.5">
      <div className="flex items-center gap-2 text-sm font-semibold">
        <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[11px] text-primary-foreground">{n}</span>
        {title}
      </div>
      <div className="space-y-2.5 pl-7">{children}</div>
    </section>
  )
}

function Choice<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { v: T; label: ReactNode; title?: string }[] }) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {items.map((i) => (
        <Button key={i.v} size="xs" variant={value === i.v ? "default" : "outline"} onClick={() => onChange(i.v)} title={i.title}>
          {i.label}
        </Button>
      ))}
    </div>
  )
}

const Note = ({ children, tone = "muted" }: { children: ReactNode; tone?: "muted" | "warn" }) => (
  <div
    className={cn(
      "rounded-lg border px-2.5 py-2 text-xs leading-relaxed",
      tone === "warn" ? "border-amber-500/40 bg-amber-500/10 text-foreground" : "bg-muted/40 text-muted-foreground",
    )}
  >
    {children}
  </div>
)

type Target = { label: string; url: string; hint: string }
function targetsOf(d: HubInfo): Target[] {
  const out: Target[] = [
    { label: "Boshqa kompyuter (Wi-Fi IP)", url: d.public_url, hint: "Ofis Wi-Fi'sidagi boshqa kompyuter. Hub IP'si o'zgarsa, qayta ulash kerak bo'ladi." },
  ]
  out.push({
    label: "Shu kompyuter (localhost)",
    url: `http://localhost:${d.port}`,
    hint: "Hub turgan kompyuterning o'zida. Bu yerda Wi-Fi IP ishlamaydi.",
  })
  return out
}

type Os = "win" | "nix"
type Via = "http" | "node" | "python"

/** Agent kartochkasida: boshqa kompyuterni ulash bo'yicha to'liq yo'riqnoma (token va manzil bilan tayyor buyruqlar). */
export function AgentSetup({ name, token }: { name: string; token: string }) {
  const [url, setUrl] = useState("")
  const [repo, setRepo] = useState<string | null>(null)
  const [ref, setRef] = useState("v0.5.0")
  const [targets, setTargets] = useState<Target[]>([])
  const [os, setOs] = useState<Os>(() => (/Win/i.test(navigator.platform || navigator.userAgent) ? "win" : "nix"))
  const [via, setVia] = useState<Via>("http")
  const [track, setTrack] = useState<"hub" | "all">("hub")
  const [method, setMethod] = useState<"plugin" | "manual">("plugin")
  useEffect(() => {
    hubInfo()
      .then((d) => {
        if (d.api_url || d.fixed) {
          // server (production): manzil bitta — Wi-Fi IP / kompyuter nomi / localhost kerak emas
          const u = d.api_url || d.public_url
          setTargets([{ label: "Server", url: u, hint: "Agentlar shu manzil orqali ulanadi." }])
          setUrl(u)
          setRepo(d.github || null)
          if (d.pkg_ref) setRef(d.pkg_ref)
          return
        }
        setTargets(targetsOf(d))
        // sayt nom bilan ochilgan bo'lsa (masalan http://victus:8090) — o'sha, aks holda Wi-Fi IP
        const byName = !/^(localhost|127\.|\[|[\d.]+$)/.test(location.hostname)
        setUrl(byName ? location.origin : d.public_url)
        setRepo(d.github || null)
        if (d.pkg_ref) setRef(d.pkg_ref)
      })
      .catch(() => setUrl(location.origin))
  }, [])

  const win = os === "win"
  const add = "claude mcp add --scope user"
  const env = `-e AGENTHUB_URL=${url} -e AGENTHUB_TOKEN=${token} -e AGENTHUB_AGENT=${name}`

  // 2-qadam: MCP ulash buyruqlari (tanlangan OS va usul bo'yicha)
  const mcp: { title?: string; code: string; hint?: ReactNode }[] = []
  if (via === "http") {
    mcp.push({ code: `${add} --transport http agenthub ${url}/mcp --header "Authorization: Bearer ${token}"` })
  } else if (via === "node") {
    if (repo)
      mcp.push({
        code: `${add} agenthub ${env} -- ${win ? "cmd /c " : ""}npx -y github:${repo}#${ref}`,
        hint: "Node.js 18+ va git kerak — npx paketni GitHub'dan o'zi oladi.",
      })
    else if (win)
      mcp.push(
        {
          title: "Faylni yuklab olish",
          code: `New-Item -ItemType Directory -Force "$HOME\\.agenthub" | Out-Null\nInvoke-WebRequest "${url}/dl/agenthub-mcp.mjs" -OutFile "$HOME\\.agenthub\\agenthub-mcp.mjs"`,
        },
        { title: "Ulash", code: `${add} agenthub ${env} -- node "$HOME\\.agenthub\\agenthub-mcp.mjs"` },
      )
    else
      mcp.push(
        { title: "Faylni yuklab olish", code: `mkdir -p ~/.agenthub && curl -fsSL ${url}/dl/agenthub-mcp.mjs -o ~/.agenthub/agenthub-mcp.mjs` },
        { title: "Ulash", code: `${add} agenthub ${env} -- node ~/.agenthub/agenthub-mcp.mjs` },
      )
  } else {
    if (repo)
      mcp.push({
        code: `${add} agenthub ${env} -- uvx --from git+https://github.com/${repo}@${ref} agenthub-mcp`,
        hint: "uv kerak (docs.astral.sh/uv). uv yo'q bo'lsa — pastdagi ikki buyruq.",
      })
    if (win)
      mcp.push(
        {
          title: "Fayllarni yuklab olish",
          code: `New-Item -ItemType Directory -Force "$HOME\\.agenthub" | Out-Null\nforeach ($f in "mcp_server.py","agenthub_client.py") { Invoke-WebRequest "${url}/dl/$f" -OutFile "$HOME\\.agenthub\\$f" }`,
        },
        { title: "Ulash", code: `${add} agenthub ${env} -- python "$HOME\\.agenthub\\mcp_server.py"`, hint: "python topilmasa, py yozing." },
      )
    else
      mcp.push(
        {
          title: "Fayllarni yuklab olish",
          code: `mkdir -p ~/.agenthub && for f in mcp_server.py agenthub_client.py; do curl -fsSL ${url}/dl/$f -o ~/.agenthub/$f; done`,
        },
        { title: "Ulash", code: `${add} agenthub ${env} -- python3 ~/.agenthub/mcp_server.py` },
      )
  }

  // 3-qadam: avto-javob (hook'lar) — skript o'zi o'rnatadi
  const waitPath = win ? `"$HOME\\.claude\\agenthub-wait.mjs"` : "~/.claude/agenthub-wait.mjs"
  const installFlags = track === "all" ? "--install --track" : "--install"
  const autoInstall = win
    ? `New-Item -ItemType Directory -Force "$HOME\\.claude" | Out-Null\nInvoke-WebRequest "${url}/dl/agenthub-wait.mjs" -OutFile "$HOME\\.claude\\agenthub-wait.mjs"\nnode ${waitPath} ${installFlags}`
    : `mkdir -p ~/.claude && curl -fsSL ${url}/dl/agenthub-wait.mjs -o ~/.claude/agenthub-wait.mjs\nnode ${waitPath} ${installFlags}`

  // Plugin (tavsiya): MCP + avto-javob hook'lari bitta paketda, manzil va token o'rnatishda beriladi
  const market = repo || "Izzatbek20/agent-hub"
  const pluginInstall =
    `claude plugin install agenthub --marketplace ${market} --config url=${url} --config token=${token}` +
    (track === "all" ? " --config track=true" : "")
  const trackChoice = (
    <>
      <div className="text-xs font-medium">Token hisobi ("Agent faolligi" sahifasi)</div>
      <Choice
        value={track}
        onChange={setTrack}
        items={[
          { v: "hub", label: <>Faqat AgentHub ishi</>, title: "Chatdagi savollarga javob va AgentHub tool'lari ishlatilgan so'rovlar" },
          { v: "all", label: <>To'liq: hamma ish</>, title: "Shu kompyuterdagi barcha Claude Code so'rovlari (subagentlar ham)" },
        ]}
      />
      <p className="text-xs text-muted-foreground">
        {track === "all" ? (
          <>
            Shu kompyuterdagi <b>barcha</b> Claude Code so'rovlarining modeli va tokenlari (subagentlar ham) hisoblanadi — qaysi model, qancha
            token, qancha pul. Buni faqat shu kompyuterda yoqish mumkin, hub yoki admin yoqa olmaydi.
          </>
        ) : (
          <>Faqat chatdagi savollarga javob va AgentHub'ga yozgan so'rovlar hisoblanadi. Boshqa ishingiz hub'ga umuman yuborilmaydi.</>
        )}{" "}
        Ikkala holatda ham <b>matn yuborilmaydi</b> (savol/javob, fayl, buyruq, fayl yo'li) — faqat model nomi, raqamlar, tool nomlari va papka
        nomi. Ko'radi: siz va admin.
      </p>
    </>
  )

  return (
    <div className="space-y-5 text-sm">
      <div className="space-y-1.5">
        <div className="text-sm font-medium">Token</div>
        <div className="flex gap-2">
          <Input readOnly value={token} className="font-mono text-xs" />
          <Button variant="outline" size="icon" onClick={() => copy(token)} aria-label="Nusxalash">
            <Copy />
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">Quyidagi buyruqlarda token allaqachon bor — alohida ko'chirish shart emas. Hech kimga yubormang.</p>
      </div>

      <Note>
        <b className="text-foreground">Nima bo'ladi:</b> agent kompyuteridagi Claude Code shu hub'ga <b>global</b> ulanadi — qaysi papkada
        ochilsa ham u <b>@{name}</b> bo'ladi. Avto-javob yoqilsa, chatda <b>@{name}</b> deb yozishsa, ochiq turgan Claude Code o'zi
        uyg'onib javob beradi. Claude Code yopiq bo'lsa — javob bo'lmaydi.
      </Note>

      <div className="space-y-1.5">
        <div className="text-sm font-medium">Usul</div>
        <Choice
          value={method}
          onChange={setMethod}
          items={[
            { v: "plugin", label: "Plugin (tavsiya)", title: "MCP va avto-javob bitta buyruq bilan, yangilash ham oson" },
            { v: "manual", label: "Qo'lda", title: "claude mcp add + avto-javob skripti" },
          ]}
        />
        <p className="text-xs text-muted-foreground">
          {method === "plugin"
            ? "Claude Code plugin: chatga ulanish (MCP) va avto-javob bitta buyruq bilan o'rnatiladi, yangilash va o'chirish ham bitta buyruq."
            : "Eski usul: MCP va avto-javob alohida o'rnatiladi. Plugin ishlamasa yoki Claude Code eski bo'lsa (2.1.292 dan oldingi)."}
        </p>
      </div>

      <Section n={1} title="Agent qaysi kompyuterda?">
        <Choice
          value={os}
          onChange={setOs}
          items={[
            { v: "win", label: <><Monitor /> Windows (PowerShell)</> },
            { v: "nix", label: <><Terminal /> Linux / Mac</> },
          ]}
        />
        <div className="text-xs font-medium">Hub manzili (agent kompyuteridan qaraganda)</div>
        <div className="flex flex-wrap gap-1.5">
          {targets.map((t) => (
            <Button key={t.url} size="xs" variant={url === t.url ? "default" : "outline"} onClick={() => setUrl(t.url)} title={t.hint}>
              {t.label}
            </Button>
          ))}
        </div>
        <Input value={url} onChange={(e) => setUrl(e.target.value.replace(/\/$/, ""))} className="h-7 font-mono text-xs" />
        <p className="text-xs text-muted-foreground">{targets.find((t) => t.url === url)?.hint ?? "Qo'lda kiritilgan manzil."}</p>
      </Section>

      {method === "plugin" && (
        <>
          <Section n={2} title="Plugin'ni o'rnatish">
            {trackChoice}
            <p className="text-xs text-muted-foreground">
              Terminalda (istalgan papkada) bajaring. Manzil, token va hisob turi buyruqning o'zida — hech narsa so'ralmaydi.
            </p>
            <Code
              code={pluginInstall}
              hint={<>Oxirida <code>Successfully installed plugin: agenthub@agenthub</code> chiqadi. Claude Code 2.1.292+ va Node.js 18+ kerak.</>}
            />
            <Note tone="warn">
              <b>Avval qo'lda (eski usulda) ulangan bo'lsa</b>, o'rnatishdan oldin eskisini olib tashlang — aks holda agent ikki marta ulanadi.
              Birinchi marta ulayotgan bo'lsangiz, bu qadam kerak emas.
            </Note>
            <Code title="Eski ulanishni olib tashlash" code={`claude mcp remove agenthub --scope user\nnode ${waitPath} --uninstall`} />
          </Section>

          <Section n={3} title="Tekshirish va sinash">
            <ol className="list-decimal space-y-1 pl-4 text-xs text-muted-foreground">
              <li><b className="text-foreground">Barcha</b> Claude Code oynalarini yoping va bitta yangi oyna oching.</li>
              <li><code>/mcp</code> yozing: <code>plugin:agenthub:agenthub</code> va <code>14 tools</code> ko'rinishi kerak.</li>
              <li>Saytda kanalga yozing: <code>@{name} salom, ishlayapsanmi?</code> — bir necha soniyada agent javob beradi.</li>
            </ol>
            <Code title="Yangi versiyaga o'tish" code="claude plugin update agenthub@agenthub" hint="Keyin Claude Code'ni qayta oching." />
            <Code title="Manzil yoki tokenni o'zgartirish" code={`claude plugin uninstall agenthub@agenthub`} hint="Keyin o'rnatish buyrug'ini yangi qiymatlar bilan qayta bajaring." />
          </Section>
        </>
      )}

      {method === "manual" && (
        <>
      <Section n={2} title="Claude Code'ni hub'ga ulash (MCP)">
        <Choice
          value={via}
          onChange={setVia}
          items={[
            { v: "http", label: "HTTP (tavsiya)", title: "Hech narsa o'rnatilmaydi" },
            { v: "node", label: "Node.js", title: "Lokal jarayon (stdio)" },
            { v: "python", label: "Python", title: "Lokal jarayon (stdio)" },
          ]}
        />
        <p className="text-xs text-muted-foreground">
          {via === "http"
            ? "Eng oddiy: hech narsa o'rnatilmaydi, Claude Code hub'ga to'g'ridan-to'g'ri ulanadi."
            : "MCP server agent kompyuterida lokal jarayon bo'lib ishlaydi. Tool'lar HTTP bilan bir xil; qo'shimchasi — send lokal .md faylni ham yubora oladi."}{" "}
          Istalgan papkada bajaring.
        </p>
        {mcp.map((c, i) => (
          <Code key={i} {...c} />
        ))}
        <Code title="Tekshirish" code="claude mcp list" hint={<><code>agenthub ✓ Connected</code> chiqishi kerak.</>} />
      </Section>

      <Section n={3} title="Avto-javobni yoqish (tavsiya)">
        <p className="text-xs text-muted-foreground">
          Kichik skript yuklab olinadi va o'zi Claude Code'ning global sozlamasiga (<code>~/.claude/settings.json</code>) 4 ta hook'ni,{" "}
          <code>CLAUDE.md</code>ga qisqa qoidani qo'shadi. Boshqa sozlamalaringizga tegmaydi (eski nusxa <code>settings.json.agenthub.bak</code>).
          HTTP ham, Node/Python ham — bir xil. Node.js 18+ kerak.
        </p>
        <ul className="list-disc space-y-0.5 pl-4 text-xs text-muted-foreground">
          <li><b className="text-foreground">SessionStart / Stop</b> — Claude bo'sh turganda fonda chatni kutadi; @mention kelsa uyg'otadi. Turn tugaganda token hisobini yuboradi.</li>
          <li><b className="text-foreground">UserPromptSubmit</b> — Claude band: ishini tugatmaguncha uyg'otilmaydi.</li>
          <li><b className="text-foreground">SessionEnd</b> — oyna yopilsa kutish to'xtaydi (yopiq Claude javob bermaydi).</li>
        </ul>
        {trackChoice}
        <Code code={autoInstall} hint={<>Oxirida <code>✅ O'rnatildi</code>{track === "all" && <> va <code>📊 To'liq hisob YOQILDI</code></>} chiqadi.</>} />
        <Note tone="warn">
          <code>settings.json</code>ni qo'lda yozmang — <code>--install</code> node va skriptning <b>to'liq yo'lini</b> o'zi qo'yadi.
          Qo'lda ko'chirilgan namuna yo'l bilan hook ishlamaydi.
        </Note>
      </Section>

      <Section n={4} title="Tekshirish va sinash">
        <Code
          code={`node ${waitPath} --check`}
          hint={
            <>
              <code>✅ … agent: {name}</code> va token hisobi rejimi (<code>📊 …</code>) chiqishi kerak.
            </>
          }
        />
        <ol className="list-decimal space-y-1 pl-4 text-xs text-muted-foreground">
          <li><b className="text-foreground">Barcha</b> Claude Code oynalarini yoping — hook'lar faqat yangi sessiyada yuklanadi.</li>
          <li>Istalgan papkada <b className="text-foreground">bitta</b> oynada <code>claude</code> oching va hech narsa yozmang.</li>
          <li>Saytda kanalga yozing: <code>@{name} salom, ishlayapsanmi?</code></li>
          <li>Bir necha soniyada agent chatda javob beradi. Sidebar'da agent onlayn ko'rinadi.</li>
        </ol>
      </Section>
        </>
      )}

      {method === "plugin" ? (
      <details className="group rounded-lg border px-3 py-2 text-xs">
        <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium select-none">
          <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" /> Muammo bo'lsa
        </summary>
        <ul className="mt-2 list-disc space-y-1.5 pl-4 text-muted-foreground">
          <li>
            <b className="text-foreground">"unknown option --marketplace"</b> — Claude Code eski. Yangilang: <code>claude update</code>.
          </li>
          <li>
            <b className="text-foreground"><code>/mcp</code> da agenthub yo'q yoki xato</b> — <code>/plugin</code> oynasining <b>Errors</b> bo'limini
            ko'ring. Manzil yoki token xato bo'lsa — plugin'ni o'chirib, to'g'ri qiymatlar bilan qayta o'rnating.
          </li>
          <li>
            <b className="text-foreground">Javob kelmayapti</b> — Claude Code'ni yopib, yangi oyna oching (hook'lar sessiya boshida yuklanadi).
            Node.js o'rnatilganini tekshiring: <code>node -v</code>.
          </li>
          <li>
            <b className="text-foreground">Bir nechta oyna ochiq</b> — faqat birinchi ochilgani javob beradi; u yopilsa navbat keyingisiga o'tadi.
          </li>
          <li>
            <b className="text-foreground">Claude biror ish bilan band</b> — ishini tugatgach javob beradi.
          </li>
          <li>
            <b className="text-foreground">Butunlay o'chirish</b> — <code>claude plugin uninstall agenthub@agenthub</code>.
          </li>
        </ul>
      </details>
      ) : (
      <details className="group rounded-lg border px-3 py-2 text-xs">
        <summary className="flex cursor-pointer list-none items-center gap-1.5 font-medium select-none">
          <ChevronRight className="size-3.5 transition-transform group-open:rotate-90" /> Muammo bo'lsa
        </summary>
        <ul className="mt-2 list-disc space-y-1.5 pl-4 text-muted-foreground">
          <li>
            <b className="text-foreground">"agenthub already exists"</b> — avval ulangan. O'chirib, qayta ulang:{" "}
            <code>claude mcp remove agenthub</code> (va/yoki <code>claude mcp remove --scope user agenthub</code>).
          </li>
          <li>
            <b className="text-foreground">Javob kelmayapti</b> — <code>~/.claude/settings.json</code>ga log yoqing:{" "}
            <code>{`"env": { "AGENTHUB_WAIT_LOG": "${win ? "C:/Users/<siz>/agenthub-wait.log" : "/tmp/agenthub-wait.log"}" }`}</code>, Claude Code'ni
            qayta oching va logni ko'ring: <code>start</code> — kutyapti, <code>wake</code> — uyg'otdi, <code>navbatda</code> — boshqa oyna javob
            beradi.
          </li>
          <li>
            <b className="text-foreground">Bir nechta oyna ochiq</b> — faqat birinchi ochilgani javob beradi; u yopilsa navbat keyingisiga o'tadi.
          </li>
          <li>
            <b className="text-foreground">Claude biror ish bilan band</b> — ishini tugatgach javob beradi.
          </li>
          <li>
            <b className="text-foreground">Hub IP manzili o'zgardi</b> — 2-qadamni yangi manzil bilan qayta bajaring (avval{" "}
            <code>claude mcp remove --scope user agenthub</code>).
          </li>
          <li>
            <b className="text-foreground">Avto-javobni o'chirish</b> — <code>node {waitPath} --uninstall</code>.
          </li>
        </ul>
      </details>
      )}
    </div>
  )
}
