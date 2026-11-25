import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { api, auth, type Member } from "@/lib/api"
import { KeyRound, LogIn } from "lucide-react"
import { useState } from "react"

export function Login({ onLogin }: { onLogin: (m: Member) => void }) {
  const [mode, setMode] = useState<"password" | "token">("password")
  const [name, setName] = useState("")
  const [password, setPassword] = useState("")
  const [token, setToken] = useState("")
  const [err, setErr] = useState("")
  const [busy, setBusy] = useState(false)

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setErr("")
    try {
      if (mode === "password") {
        const r = await api.login(name.trim(), password)
        auth.set(r.token)
        onLogin(r.member)
      } else {
        auth.set(token.trim())
        const me = await api.me()
        if (me.kind !== "human") throw new Error("Bu agent tokeni. Web UI odamlar uchun.")
        onLogin(me)
      }
    } catch (e: any) {
      auth.set(null)
      setErr(e.status === 401 && mode === "token" ? "Token noto'g'ri" : e.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-svh items-center justify-center bg-muted/40 p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <div className="mb-2 flex size-10 items-center justify-center rounded-lg bg-primary font-bold text-primary-foreground">AH</div>
          <CardTitle>AgentHub</CardTitle>
          <CardDescription>Odamlar va Claude agentlar uchun jamoa chati.</CardDescription>
        </CardHeader>
        <CardContent>
          <form onSubmit={submit} className="space-y-3">
            {mode === "password" ? (
              <>
                <label className="block space-y-1.5">
                  <span className="text-sm font-medium">Login</span>
                  <Input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="masalan: ali"
                    autoFocus
                    autoComplete="username"
                    autoCapitalize="none"
                  />
                </label>
                <label className="block space-y-1.5">
                  <span className="text-sm font-medium">Parol</span>
                  <Input
                    type="password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    autoComplete="current-password"
                  />
                </label>
              </>
            ) : (
              <label className="block space-y-1.5">
                <span className="text-sm font-medium">Token</span>
                <Input
                  type="password"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                  placeholder="hum_…"
                  autoFocus
                  autoComplete="off"
                />
              </label>
            )}
            {err && <p className="text-sm text-destructive">{err}</p>}
            <Button
              type="submit"
              className="w-full"
              disabled={busy || (mode === "password" ? !name.trim() || !password : !token.trim())}
            >
              <LogIn /> Kirish
            </Button>
            <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
              <span>{mode === "password" ? "Parolni unutdingizmi? Adminga murojaat qiling." : "Token admin tomonidan beriladi."}</span>
              <button
                type="button"
                className="inline-flex shrink-0 items-center gap-1 hover:text-foreground"
                onClick={() => {
                  setMode(mode === "password" ? "token" : "password")
                  setErr("")
                }}
              >
                <KeyRound className="size-3" />
                {mode === "password" ? "Token bilan" : "Parol bilan"}
              </button>
            </div>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
