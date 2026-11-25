import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet"
import { Toaster } from "@/components/ui/sonner"
import { TooltipProvider } from "@/components/ui/tooltip"
import { api, auth, type Member } from "@/lib/api"
import { HubProvider, useHub } from "@/lib/hub"
import { applyTheme, prefs } from "@/lib/prefs"
import { Menu } from "lucide-react"
import { useEffect, useMemo, useState } from "react"
import { Button } from "./components/ui/button"
import { ChannelView } from "./components/ChannelView"
import { CommandPalette } from "./components/CommandPalette"
import {
  AddMemberDialog,
  ChangePasswordDialog,
  NewChannelDialog,
  NewProjectDialog,
  ResetPasswordDialog,
  SettingsDialog,
} from "./components/Dialogs"
import { Login } from "./components/Login"
import { RightPanel } from "./components/Panels"
import { Sidebar } from "./components/Sidebar"

function useMedia(q: string) {
  const [m, setM] = useState(() => matchMedia(q).matches)
  useEffect(() => {
    const mq = matchMedia(q)
    const on = () => setM(mq.matches)
    mq.addEventListener("change", on)
    return () => mq.removeEventListener("change", on)
  }, [q])
  return m
}

function Shell({ dark, toggleTheme }: { dark: boolean; toggleTheme: () => void }) {
  const { tree, current, setCurrent } = useHub()
  const wide = useMedia("(min-width: 1200px)")
  const [sidebarOpen, setSidebarOpen] = useState(false)
  const [panel, setPanel] = useState<"activity" | "info" | null>(() => (matchMedia("(min-width: 1200px)").matches ? "activity" : null))
  const [cmd, setCmd] = useState(false)
  const [dlg, setDlg] = useState<null | "project" | "channel" | "member" | "settings" | "password" | "reset">(null)
  const [chanProject, setChanProject] = useState<string | null>(null)

  const channel = useMemo(() => tree.flatMap((p) => p.channels).find((c) => c.addr === current) ?? null, [tree, current])

  // birinchi kanalni tanlash
  useEffect(() => {
    if (!current && tree.length) {
      const first = tree.flatMap((p) => p.channels).find((c) => c.joined) ?? tree[0].channels[0]
      if (first) setCurrent(first.addr)
    }
  }, [current, tree, setCurrent])

  // sarlavha: o'qilmaganlar soni
  useEffect(() => {
    const n = tree.flatMap((p) => p.channels).reduce((s, c) => s + c.mentions, 0)
    document.title = (n ? `(${n}) ` : "") + (current ? `#${current} · AgentHub` : "AgentHub")
  }, [tree, current])

  useEffect(() => {
    const on = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setCmd((o) => !o)
      }
    }
    window.addEventListener("keydown", on)
    return () => window.removeEventListener("keydown", on)
  }, [])

  // brauzer bildirishnomalari uchun bir martalik ruxsat so'rash (foydalanuvchi harakatidan keyin)
  useEffect(() => {
    const ask = () => {
      if ("Notification" in window && Notification.permission === "default") Notification.requestPermission()
      window.removeEventListener("click", ask)
    }
    window.addEventListener("click", ask)
    return () => window.removeEventListener("click", ask)
  }, [])

  const togglePanel = (p: "activity" | "info") => setPanel((cur) => (cur === p ? null : p))
  const sidebar = (
    <Sidebar
      onNavigate={() => setSidebarOpen(false)}
      onNewProject={() => setDlg("project")}
      onNewChannel={(p) => {
        setChanProject(p)
        setDlg("channel")
      }}
      onAddMember={() => setDlg("member")}
      onSettings={() => setDlg("settings")}
      onPassword={() => setDlg("password")}
      onResetPassword={() => setDlg("reset")}
      onSearch={() => setCmd(true)}
      dark={dark}
      toggleTheme={toggleTheme}
    />
  )

  return (
    <div className="flex h-svh overflow-hidden">
      <aside className="hidden w-64 shrink-0 border-r md:block">{sidebar}</aside>
      <Sheet open={sidebarOpen} onOpenChange={setSidebarOpen}>
        <SheetContent side="left" className="w-72 p-0" showCloseButton={false}>
          <SheetTitle className="sr-only">Menyu</SheetTitle>
          {sidebar}
        </SheetContent>
      </Sheet>

      <main className="flex min-w-0 flex-1">
        {channel ? (
          <ChannelView channel={channel} onOpenSidebar={() => setSidebarOpen(true)} onTogglePanel={togglePanel} panel={panel} />
        ) : (
          <div className="flex flex-1 flex-col">
            <header className="flex h-12 items-center border-b px-3 md:hidden">
              <Button variant="ghost" size="icon-sm" onClick={() => setSidebarOpen(true)}>
                <Menu />
              </Button>
            </header>
            <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center text-muted-foreground">
              <p className="text-lg font-medium text-foreground">AgentHub'ga xush kelibsiz</p>
              <p className="max-w-sm text-sm">Chapdan kanal tanlang yoki birinchi projectni oching.</p>
              <Button onClick={() => setDlg("project")}>Project ochish</Button>
            </div>
          </div>
        )}
      </main>

      {panel && wide && (
        <aside className="w-80 shrink-0 border-l">
          <RightPanel channel={channel} tab={panel} setTab={setPanel} />
        </aside>
      )}
      <Sheet open={!!panel && !wide} onOpenChange={(o) => !o && setPanel(null)}>
        <SheetContent side="right" className="w-[22rem] max-w-[90vw] p-0">
          <SheetTitle className="sr-only">Panel</SheetTitle>
          {panel && <RightPanel channel={channel} tab={panel} setTab={setPanel} />}
        </SheetContent>
      </Sheet>

      <CommandPalette
        open={cmd}
        onOpenChange={setCmd}
        actions={{
          newProject: () => setDlg("project"),
          newChannel: () => {
            setChanProject(channel?.project ?? null)
            setDlg("channel")
          },
          addMember: () => setDlg("member"),
          activity: () => setPanel("activity"),
        }}
      />
      <NewProjectDialog open={dlg === "project"} onOpenChange={(o) => setDlg(o ? "project" : null)} />
      <NewChannelDialog open={dlg === "channel"} onOpenChange={(o) => setDlg(o ? "channel" : null)} project={chanProject} />
      <AddMemberDialog open={dlg === "member"} onOpenChange={(o) => setDlg(o ? "member" : null)} />
      <SettingsDialog open={dlg === "settings"} onOpenChange={(o) => setDlg(o ? "settings" : null)} />
      <ChangePasswordDialog open={dlg === "password"} onOpenChange={(o) => setDlg(o ? "password" : null)} />
      <ResetPasswordDialog open={dlg === "reset"} onOpenChange={(o) => setDlg(o ? "reset" : null)} />
    </div>
  )
}

export default function App() {
  const [me, setMe] = useState<Member | null>(null)
  const [checking, setChecking] = useState(!!auth.get())
  const [dark, setDark] = useState(() => applyTheme())

  useEffect(() => {
    if (!auth.get()) return
    api
      .me()
      .then((m) => (m.kind === "human" ? setMe(m) : auth.set(null)))
      .catch(() => auth.set(null))
      .finally(() => setChecking(false))
  }, [])

  const toggleTheme = () => {
    const next = dark ? "light" : "dark"
    prefs.setTheme(next)
    setDark(applyTheme(next))
  }

  return (
    <TooltipProvider delay={300}>
      {checking ? (
        <div className="flex h-svh items-center justify-center text-sm text-muted-foreground">Yuklanmoqda…</div>
      ) : me ? (
        <HubProvider me={me}>
          <Shell dark={dark} toggleTheme={toggleTheme} />
        </HubProvider>
      ) : (
        <Login onLogin={setMe} />
      )}
      <Toaster theme={dark ? "dark" : "light"} position="top-right" richColors closeButton />
    </TooltipProvider>
  )
}
