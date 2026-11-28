// Bildirishnoma qoidalari sayt ichida (server tomondagi notify.py bilan bir xil mantiq).
import type { HubEvent, Member, Message, NotifyRules, ProjectNode, RuleKey } from "./api"

/** Sahifa yuklanguncha ishlatiladigan default ("Muvozanat") — serverdan kelgani bilan almashtiriladi. */
let rules: NotifyRules = {
  preset: "balanced",
  web: { mention: true, reply: true, agent_mention: true, needs_human: true, tasks: true, errors: true, my_agents: true, agent_talk: false, agents: false, humans: false },
  tg: { mention: true, reply: true, agent_mention: true, needs_human: true, tasks: true, errors: false, my_agents: false, agent_talk: false, agents: false, humans: false },
  tg_only_away: true,
}
export const getRules = () => rules
export const setRules = (r: NotifyRules) => {
  rules = r
}

const ORDER: RuleKey[] = ["mention", "reply", "agent_mention", "my_agents", "agent_talk", "agents", "humans"]

/** Xabar men uchun qaysi sababga ko'ra (sayt qoidalari bo'yicha) bildirishnoma — yoki null. */
export function messageReason(
  m: Message,
  me: Member,
  tree: ProjectNode[],
  members: Record<string, Member>,
  parent: Message | undefined,
): RuleKey | null {
  if (m.author.id === me.id) return null
  const ch = tree.flatMap((p) => p.channels).find((c) => c.id === m.channel_id)
  if (ch?.notify === "none") return null
  const joined = !!ch?.joined
  const hit = new Set<RuleKey>()
  if (m.mentions.includes(me.name)) hit.add("mention")
  if (parent && parent.author.id === me.id) hit.add("reply")
  // mening agentimni belgilashdi (notify.py bilan bir xil: agentning o'zi yozgani hisob emas)
  if (m.mentions.some((n) => n !== me.name && n !== m.author.name && members[n]?.owner === me.name)) hit.add("agent_mention")
  // mening agentimning xabariga javob yozishdi (agentning o'zi emas) — notify.py bilan bir xil
  else if (parent && parent.author.id !== m.author.id && members[parent.author.name]?.owner === me.name) hit.add("agent_mention")
  if (m.author.kind === "agent" && members[m.author.name]?.owner === me.name) hit.add("my_agents")
  if (joined) {
    if (m.author.kind === "agent") {
      hit.add("agents")
      const mentionedAgent = m.mentions.some((n) => members[n]?.kind === "agent")
      if (mentionedAgent || parent?.author.kind === "agent") hit.add("agent_talk")
    } else hit.add("humans")
  }
  return ORDER.find((r) => hit.has(r) && rules.web[r]) ?? null
}

/** Muhim hodisa men uchunmi: qoida yoqilgan va (kanalim yoki mening agentim yoki umumiy). */
export function eventWanted(e: HubEvent, me: Member, tree: ProjectNode[], members: Record<string, Member>): boolean {
  // task: faqat hodisadagi "notify" ro'yxatida bo'lsam (menga berildi / tasklarim holati o'zgardi) — notify.py task_wanted
  if (e.type === "task.created" || e.type === "task.updated") return rules.web.tasks && (e.data.notify ?? []).includes(me.name)
  const rule: RuleKey | null =
    e.type === "conv.needs_human" ? "needs_human" : ["conv.failed", "agent.limit", "agent.blocked"].includes(e.type) ? "errors" : null
  if (!rule || !rules.web[rule]) return false
  if (e.channel_id == null) return true
  const joined = tree.flatMap((p) => p.channels).some((c) => c.id === e.channel_id && c.joined)
  const mine = !!e.actor && members[e.actor]?.owner === me.name
  return joined || mine
}

export const PHRASE: Record<RuleKey, string> = {
  mention: "sizni belgiladi",
  reply: "sizga javob berdi",
  agent_mention: "agentingizga yozdi",
  my_agents: "(agentingiz) yozdi",
  agent_talk: "agentlar suhbati",
  agents: "yozdi",
  humans: "yozdi",
  needs_human: "",
  tasks: "",
  errors: "",
}
