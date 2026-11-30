// Loyiha logosi (fayl: public/logo.svg; PNG: apple-touch-icon.png 180, logo-512.png — Telegram bot/GitHub uchun)
import { cn } from "@/lib/utils"

export function Logo({ className }: { className?: string }) {
  return <img src="/logo.svg" alt="AgentHub" draggable={false} className={cn("size-7 shrink-0 select-none", className)} />
}
