import { ContextMenu, ContextMenuContent, ContextMenuItem, ContextMenuSeparator, ContextMenuTrigger } from "@/components/ui/context-menu"
import { Fragment, type ReactNode } from "react"

export type MenuAct = {
  label: ReactNode
  icon: ReactNode
  run: () => void
  danger?: boolean
  /** oldidan ajratuvchi chiziq */
  sep?: boolean
  hidden?: boolean
  /** ko'rinadi, lekin bosib bo'lmaydi (masalan ruxsat yo'q) */
  disabled?: boolean
}

/** Sichqonchaning o'ng tugmasi (telefonda uzoq bosish) bilan ochiladigan menyu. */
export function RightMenu({ acts, children }: { acts: MenuAct[]; children: ReactNode }) {
  const list = acts.filter((a) => !a.hidden)
  return (
    <ContextMenu>
      <ContextMenuTrigger render={<div />}>{children}</ContextMenuTrigger>
      <ContextMenuContent className="w-56">
        {list.map((a, i) => (
          <Fragment key={i}>
            {a.sep && i > 0 && <ContextMenuSeparator />}
            <ContextMenuItem variant={a.danger ? "destructive" : "default"} disabled={a.disabled} onClick={a.run}>
              {a.icon} {a.label}
            </ContextMenuItem>
          </Fragment>
        ))}
      </ContextMenuContent>
    </ContextMenu>
  )
}

/** Asosiy yozish maydoniga matn qo'shish (masalan "@nom "). */
export const insertToComposer = (text: string) => window.dispatchEvent(new CustomEvent("ah:insert", { detail: text }))
