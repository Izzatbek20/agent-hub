import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useEffect, useState, type ReactNode } from "react"
import { toast } from "sonner"

type Ask = {
  title: string
  description?: ReactNode
  confirm?: string
  destructive?: boolean
  /** Xavfli amallar uchun: foydalanuvchi shu so'zni yozishi kerak (masalan kanal nomi). */
  typeToConfirm?: string
  action: () => Promise<unknown>
}

/** Istalgan joydan tasdiqlash oynasi: confirmAction({ title, action }) */
export const confirmAction = (a: Ask) => window.dispatchEvent(new CustomEvent("ah:confirm", { detail: a }))

export function ConfirmHost() {
  const [ask, setAsk] = useState<Ask | null>(null)
  const [typed, setTyped] = useState("")
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    const on = (e: Event) => {
      setTyped("")
      setAsk((e as CustomEvent<Ask>).detail)
    }
    window.addEventListener("ah:confirm", on)
    return () => window.removeEventListener("ah:confirm", on)
  }, [])
  const ok = !ask?.typeToConfirm || typed.trim() === ask.typeToConfirm
  const run = async () => {
    if (!ask || !ok) return
    setBusy(true)
    try {
      await ask.action()
      setAsk(null)
    } catch (e: any) {
      toast.error(e.message)
    } finally {
      setBusy(false)
    }
  }
  return (
    <Dialog open={!!ask} onOpenChange={(o) => !o && setAsk(null)}>
      <DialogContent>
        {ask && (
          <form
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault()
              run()
            }}
          >
            <DialogHeader>
              <DialogTitle>{ask.title}</DialogTitle>
              {ask.description && <DialogDescription>{ask.description}</DialogDescription>}
            </DialogHeader>
            {ask.typeToConfirm && (
              <label className="block space-y-1.5 text-sm">
                <span>
                  Tasdiqlash uchun <b className="font-mono">{ask.typeToConfirm}</b> deb yozing:
                </span>
                <Input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
              </label>
            )}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setAsk(null)}>
                Bekor qilish
              </Button>
              <Button type="submit" variant={ask.destructive ? "destructive" : "default"} disabled={busy || !ok} autoFocus={!ask.typeToConfirm}>
                {ask.confirm ?? "Ha"}
              </Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  )
}
