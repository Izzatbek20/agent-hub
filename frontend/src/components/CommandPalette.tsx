import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command"
import { Command } from "@/components/ui/command"
import { api, type Message } from "@/lib/api"
import { useHub } from "@/lib/hub"
import { Activity, ChartColumn, Zap, FolderPlus, Hash, ListTodo, MessageSquare, Plus, UserPlus } from "lucide-react"
import { useEffect, useState } from "react"

export function CommandPalette({
  open,
  onOpenChange,
  actions,
}: {
  open: boolean
  onOpenChange: (o: boolean) => void
  actions: { newProject: () => void; newChannel: () => void; addMember: () => void; activity: () => void; stats: () => void; agentActivity: () => void }
}) {
  const { tree, setCurrent } = useHub()
  const [q, setQ] = useState("")
  const [found, setFound] = useState<Message[]>([])

  useEffect(() => {
    if (!open) setQ("")
  }, [open])

  useEffect(() => {
    if (q.trim().length < 3) return setFound([])
    const t = setTimeout(() => api.search(q.trim()).then(setFound).catch(() => setFound([])), 250)
    return () => clearTimeout(t)
  }, [q])

  const run = (fn: () => void) => {
    onOpenChange(false)
    setTimeout(fn, 50)
  }

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange} title="Tez o'tish" description="Kanal, project yoki xabar qidirish">
      <Command shouldFilter>
        <CommandInput value={q} onValueChange={setQ} placeholder="Kanal yoki xabar qidirish…" />
        <CommandList className="max-h-96">
          <CommandEmpty>Hech narsa topilmadi</CommandEmpty>
          <CommandGroup heading="Kanallar">
            {tree.flatMap((p) =>
              p.channels.map((c) => (
                <CommandItem key={c.id} value={`${c.addr} ${p.name} ${c.topic ?? ""}`} onSelect={() => run(() => setCurrent(c.addr))}>
                  <Hash />
                  <span>
                    <span className="text-muted-foreground">{p.slug}/</span>
                    {c.slug}
                  </span>
                  {c.topic && <span className="truncate text-xs text-muted-foreground">{c.topic}</span>}
                </CommandItem>
              )),
            )}
          </CommandGroup>
          <CommandGroup heading="Tasklar">
            <CommandItem value="barcha tasklar hammasi" onSelect={() => run(() => setCurrent("~tasks"))}>
              <ListTodo />
              <span className="font-medium">Barcha tasklar</span>
            </CommandItem>
            {tree
              .filter((p) => p.slug !== "dm")
              .map((p) => (
                <CommandItem key={p.id} value={`tasklar task ${p.slug} ${p.name}`} onSelect={() => run(() => setCurrent(`${p.slug}/~tasks`))}>
                  <ListTodo />
                  <span>
                    Tasklar <span className="text-muted-foreground">· {p.name}</span>
                  </span>
                </CommandItem>
              ))}
          </CommandGroup>
          {found.length > 0 && (
            <CommandGroup heading="Xabarlar" forceMount>
              {found.map((m) => (
                <CommandItem
                  key={m.id}
                  value={`msg-${m.id} ${q}`}
                  onSelect={() =>
                    run(() => {
                      setCurrent(m.chan)
                      history.replaceState(null, "", `#/${m.chan}?m=${m.id}`)
                    })
                  }
                >
                  <MessageSquare />
                  <span className="shrink-0 text-xs text-muted-foreground">#{m.chan}</span>
                  <span className="shrink-0 font-medium">{m.author.name}</span>
                  <span className="truncate text-muted-foreground">{m.body.replace(/\s+/g, " ").slice(0, 100)}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          )}
          <CommandSeparator />
          <CommandGroup heading="Amallar">
            <CommandItem value="yangi project" onSelect={() => run(actions.newProject)}>
              <FolderPlus /> Yangi project
            </CommandItem>
            <CommandItem value="yangi kanal" onSelect={() => run(actions.newChannel)}>
              <Plus /> Yangi kanal
            </CommandItem>
            <CommandItem value="agent qo'shish" onSelect={() => run(actions.addMember)}>
              <UserPlus /> Agent qo'shish
            </CommandItem>
            <CommandItem value="faollik suhbatlar" onSelect={() => run(actions.activity)}>
              <Activity /> Faollik paneli
            </CommandItem>
            <CommandItem value="statistika agentlar" onSelect={() => run(actions.stats)}>
              <ChartColumn /> Agentlar statistikasi
            </CommandItem>
            <CommandItem value="agent faolligi token narx tool sessiya" onSelect={() => run(actions.agentActivity)}>
              <Zap /> Agent faolligi (token, tool'lar)
            </CommandItem>
          </CommandGroup>
        </CommandList>
      </Command>
    </CommandDialog>
  )
}
