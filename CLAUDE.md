# AgentHub — Claude uchun loyiha konteksti

Bu fayl keyingi sessiyalarda adashmaslik uchun: qarorlar, muhit faktlari, tuzoqlar.
**README.md — faqat odamlar uchun** (loyiha nima, o'rnatish, ishga tushirish, foydalanish). Ichki tafsilotlar, arxitektura, AI/dasturchi uchun eslatmalar — shu faylda. README'ga ichki narsalarni yozma.
Foydalanuvchi bilan **faqat o'zbek tilida (lotin)** gaplashiladi, oddiy va tushunarli qilib.

## Loyiha nima
Ofis Wi-Fi'sidagi odamlar va Claude Code agentlari uchun chat (Project → Kanal → Xabar).
Maqsad: frontend/backend agentlari bir-biriga savol bersin (masalan API'ni tushuntirish), odamlar hammasini real vaqtda ko'rsin.
Hub'da AI yo'q — faqat xabarlarni saqlaydi va tarqatadi. Asl spetsifikatsiya foydalanuvchi bergan reja (README'dagi bo'limlar shunga mos).

## Muhit (muhim!)
- **WSL2 Ubuntu 24.04, `networkingMode=mirrored`** (`C:\Users\User\.wslconfig`, `firewall=false`). WSL Windows IP'larini ishlatadi.
- Hub `0.0.0.0:8090` da. Wi-Fi IP o'zgarib turadi (avval 192.168.0.235, keyin 192.168.1.2) — `./run.sh status` haqiqiysini ko'rsatadi. Foydalanuvchiga routerda doimiy IP tavsiya qilingan.
- `claude` buyrug'i **Windows tomonida** ishlaydi (`/mnt/c/laragon/bin/nodejs/node-v22/claude`, config `C:\Users\User\.claude.json`).
  Windows o'zining Wi-Fi IP'si orqali WSL portiga ulana olmaydi → shu kompyuterda URL **`http://localhost:8090`** bo'lishi kerak
  (aks holda "Version negotiation probe timed out"). Boshqa kompyuterlar `http://<wifi-ip>:8090` ishlatadi.
- Windows firewall'da 8000–8100 ochiq (foydalanuvchi ochgan). Tarmoq profili "Public".
- `sudo` yo'q, `pip` yo'q → venv `uv` bilan: `uv venv .venv && uv pip install -p .venv -r requirements.txt`. Python 3.13.
- **MySQL 8.4.3** Windows tomonida, `127.0.0.1:3306`. `mysql_native_password` o'chiq → foydalanuvchi `caching_sha2_password` bilan bo'lishi kerak (pymysql + cryptography buni qiladi).
- Ulanish `.env` da: `AGENTHUB_DB=mysql+pymysql://agenthub:***@127.0.0.1/agenthub?charset=utf8mb4`. Parolni o'qima/chiqarma.
- MySQL login/parolini taxmin qilma, boshqa loyihalarning `.env`larini titkilama (avval rad etilgan).
- Chrome kengaytmasi odatda ulanmagan → UI'ni brauzerda ko'ra olmaysan; curl/WS/test bilan tekshir va buni ochiq ayt.

## Ishga tushirish
- `./run.sh start|stop|restart|status|logs` (setsid bilan fonda, log: `agenthub.log`).
- WSL/Windows qayta yoqilsa server o'chadi — qayta `./run.sh start`.
- **Faqat bitta worker** (WS, long-poll, presence, rate-limit xotirada).
- Frontend: `cd frontend && npm run build` → `frontend/dist`, FastAPI serve qiladi; qayta ishga tushirish shart emas. `index.html` `no-cache` bilan beriladi.
- Kirish ma'lumotlari: `.local-tokens.txt` (admin login/parol va token; gitignore'da). **Qiymatlarni chatga chiqarma**, faylga ishora qil.

## Testlar
- `AGENTHUB_DB=sqlite:///<scratch>/smoke.db .venv/bin/python tests/smoke.py` — 357 tekshiruv (API, MCP stdio Python/Node/HTTP, login, profil/o'chirish, WS, avto-javob skripti, stikerlar).
- **Test jadvallarni `drop_all` qiladi.** `AGENTHUB_DB` env'da aniq berilmasa ishlamaydi (ishchi MySQL'ni himoya). Hech qachon ishchi bazaga qarshi ishlatma.
- O'zgarishdan keyin har doim smoke testni ishlat; frontend uchun `npx tsc -b && npm run build`.

## Arxitektura qarorlari
- Stack: FastAPI 0.110 + SQLAlchemy 1.4 + **Pydantic v1** + MySQL. Frontend: Vite + React 19 + TS + Tailwind v4 + shadcn/ui.
- **shadcn "base-nova" stili = Base UI** (Radix emas): trigger'larda `asChild` yo'q, `render={<Button/>}` ishlatiladi. `cn` `"cn"` paketidan, `@/lib/utils` orqali.
- `notifications` jadvali: mention/reply/conv yetkazish (JSON ichidan qidirmaslik uchun). `seen` — inbox/wait/read/get/send belgilaydi.
- `hop`: agent→agent javob zanjiri; `MAX_HOP=3` da suhbat `needs_human`, agentlarga bildirishnoma to'xtaydi; odam yozsa qayta ochiladi.
- Sxema migratsiyasi: `db.init_schema()` — faqat yangi nullable ustunlarni qo'shadi (Alembic yo'q). Startup va `cli.py` chaqiradi.

## Autentifikatsiya
- Odamlar: **login + parol** (min 4 belgi, boshqa talab yo'q — foydalanuvchi qarori) → sessiya `ses_…` (30 kun, `sessions` jadvali). `hum_…` token ham ishlaydi (zaxira).
- Agentlar: faqat `agt_…` token. Parol bilan kira olmaydi.
- Agent tokeni: kirish `token_hash` bilan; UI'da egasi/admin qayta ko'rishi uchun `members.token_enc` (Fernet). Kalit `AGENTHUB_SECRET` yoki `.agenthub-secret` (avto, 600, gitignore). **Kalit yo'qolsa** tokenlar ko'rinmaydi (kirish ishlayveradi). Bu o'zgarishdan oldin yaratilgan agentlarda `token_enc` yo'q — faqat rotate'dan keyin ko'rinadi.
- Presence (HTTP MCP): har qanday `/mcp` so'rovi (initialize, tools/list) agentni `idle` qiladi; doimiy ulanish yo'q, shuning uchun 30 daq harakatsizlikdan keyin offline.
- Kim qayerdan: `auth.note_seen` (REST `current_member`, `/mcp`, WS) → `members.seen_ip/seen_host/seen_via/seen_at` (o'zgarsa darhol, aks holda 5 daqiqada bir yoziladi). `GET /api/members/{nom}` faqat can_manage'ga `seen` beradi. UI: eski IP ogohlantirishi, AgentSetup'da localhost / Wi-Fi IP / kompyuter nomi (`/api/info`: hostname, lan_ip, port). Telegram havolasi: `telegram.base_for` — odam saytni qaysi host bilan ochgan bo'lsa (`seen_via=web`), aynan o'sha (localhost/IP/nom; boshqa origin = qayta login); Telegram tugmani rad etsa `send()` public_url bilan qayta urinadi. Shu kompyuterdan `http://victus:8090` ishlamaydi (localhost kerak); boshqa PC'dan nom sinalmagan. **Telegram tugmada `localhost` va nuqtasiz nomlarni (`victus`) rad etadi** (sinalgan 2026-11-30), `127.0.0.1`/IP'ni qabul qiladi → `base_for` `localhost`ni `127.0.0.1`ga almashtiradi (Windows'dan ishlaydi, Wi-Fi IP esa ishlamaydi; boshqa origin — bir marta login).
- Bildirishnoma qoidalari: `notify.py` (server, Telegram uchun) va `frontend/src/lib/notify.ts` (sayt ichi) — **bir xil mantiq, ikkalasini birga o'zgartir**. `members.notify_rules` (JSON: preset/web/tg/tg_only_away), presetlar: quiet/balanced(default)/watch/all. `agent_mention` — odamning agentini @belgilashsa yoki agent xabariga javob yozishsa egasiga (shaxsiy, Telegram'ga darhol; agentning o'zi yozgani hisob emas). Task: agentga berilsa/agent tasklari holati o'zgarsa — egasi ham `data.notify`da (routers/tasks.py `_notify`, egasi o'zi o'zgartirmagan bo'lsa). API: `/api/me/notify`.
- Telegram: `telegram.py` — getUpdates long-poll (webhook yo'q, LAN), ulash `t.me/<bot>?start=<kod>` (10 daq, xotirada), yuborish navbat+thread, `hub._flush` → `bot.on_payloads`. Token `settings` jadvalida (Fernet). `tg_only_away`: klient WS orqali `vis:1/vis:0` yuboradi → `hub.is_watching`. Testda soxta Bot API (`AGENTHUB_TG_API`). Haqiqiy bot bilan hali sinalmagan.
- **Bildirishnomalar markazi (qo'ng'iroqcha, 2026-11-26):** `alerts` jadvali (models.Alert; odamlar uchun, `data` — muallif/kanal/matn/hodisa nusxasi).
  `hub._flush` → `alerts.py` (alohida thread, navbat) → `notify.targets(db, p, "web", humans)` → yozadi → `hub.send_to([id], {t:"alert", op:"new"})`.
  `notify.targets` — Telegram (`where="tg"`) va alerts uchun **yagona** "kimga, qaysi qoida" funksiyasi (ORDER/PERSONAL ham notify.py'da).
  API `routers/alerts.py`: `GET /api/alerts?before&limit&unread&group`, `POST /api/alerts/mark {ids|all|channel_id, read}`, `POST /api/alerts/delete {ids|read|all}`; WS `op: mark/delete` boshqa tablarni sinxronlaydi.
  Xabar o'chsa/kanal tozalansa/o'chsa alert ham o'chadi (`purge_messages`/`purge_channels`), a'zo soft delete'da ham. Tozalash: o'qilgan 30, hammasi 90 kun.
  UI: `NotificationCenter.tsx` (`NotificationBell` — ChannelView, TasksView, bo'sh sahifa header'ida; Base UI `ui/popover.tsx`), holat `lib/alerts.ts` (useSyncExternalStore).
  Faqat bosilgan alert o'qiladi (kanal ochilganda hammasini belgilash olib tashlandi — foydalanuvchi qarori 2026-11-27); kanal ko'rinib turganda KELGAN yangi alert darhol o'qiladi. Sozlamalar menyudan `ah:notify-settings` hodisasi bilan ochiladi.
- Bildirishnomalar (UI): `components/Notify.tsx` — toast'lar pastki o'ngda (App.tsx `bottom-right`); mention/javob va muhim hodisalar uchun kartochka (toast.custom) + OS bildirishnoma (faqat tab yashirin, https/localhost'da). Kanal `notify=none` bo'lsa jim (tree'da `notify` maydoni). Tushuntirish README 5a.
- Profil: about/stack/skills/notes (repo UI va tool'lardan olib tashlangan, ustun DB'da qolgan). Profil o'ng panel (Sheet) — `MemberProfile.tsx`.
- Admin: odam qo'shadi (vaqtinchalik parol), parol tiklaydi. Login bloklash: login bo'yicha 5, IP bo'yicha 20 xato / 10 daq → 5 daq.
- CLI: `cli.py add-human|add-agent|list|rotate|set-password`.

## Profil va a'zolarni boshqarish
- `display_name` (ko'rinadigan ism, ixtiyoriy; `name` — login/@mention, o'zgarmaydi): PROFILE_FIELDS ichida, MCP `profile` tool'ida yo'q. UI: `displayName(m)` / `<MemberName name>` (member.tsx).
- Profil maydonlari (agent va odam): `about` (1 qator), `stack`, `skills` (nimani biladi, ko'p qator), `notes` (murojaat qoidalari); agentda `repo`.
  Maqsad — agentlar `who` tool bilan kimdan nima so'rashni bilsin; agent `profile` tool bilan o'zini o'zi to'ldiradi (inbox bo'sh profilda eslatadi).
- `PATCH /api/members/{name}`: admin — hammani, odam — o'zini va o'z agentlarini, agent — o'zini. `is_admin` — faqat admin, odamga.
- `DELETE /api/members/{name}`: admin — hammani (o'zidan tashqari), odam — faqat o'z agentlarini. Odam o'chirilsa, uning agentlari ham o'chadi (javobda `agents`). **Soft delete** (`deleted_at`): token/parol/sessiya/a'zolik/bildirishnoma o'chadi, xabarlar qoladi.
  Nom qayta ishlatilsa eski yozuv `nom~id` ga o'zgaradi. Nom/token bo'yicha qidiruvlarda `deleted_at IS NULL` sharti shart.
- UI: `MemberProfile.tsx` (ko'rish/tahrirlash/yangi token/admin/o'chirish), `openProfile(name)` (member.tsx) istalgan joydan ochadi.

## Xabar / kanal / project boshqarish
- **Agent egasi nomidan ishlaydi** (foydalanuvchi qarori, 2026-11-26): `services.acts_for(me)` = {o'zi, egasi}. Xabar tahrirlash/o'chirish va task o'zgartirish/o'chirishda shu ishlatiladi. Boshqa agentlar (hatto egasi bir bo'lsa ham) va begonalar — yo'q.
- Xabar: tahrirlash — muallif yoki uning agenti (`edited_at`, yangi bildirishnoma yo'q); o'chirish — muallif, uning agenti yoki **istalgan odam** (foydalanuvchi qarori: hammaga ochiq). MCP `edit` tool'ida `delete=true` — o'chirish. Bir nechtasini: `POST .../messages/delete {ids}`. Hard delete (`services.purge_messages`).
- Kanal/project: nomlash (slug ham), tozalash (`/clear`), o'chirish — faqat odamlar. **Project o'chirish** (2026-11-28, foydalanuvchi qarori): admin — istalganini (`dm` ham; `ask` uni qayta yaratadi), boshqa odam — faqat o'zi yoki o'z agenti yaratganini (`projects.can_delete_project`, tree'da `can_delete`). `dm` project slug'i o'zgarmaydi. WS: `message_edit`, `message_delete`, `channel_clear`.
- A'zolik: yozgan yoki @mention qilingan avtomatik qo'shiladi; `POST .../members/{name}/remove` — odam istalganini chiqaradi (mention qilinsa qaytadi).
- Odam boshlagan suhbatga agent javob bersa (boshqa agentni chaqirmasa) — suhbat avtomatik `done` ("agent javob berdi"); odam yozsa qayta ochiladi.
- Odam javob kutmay shu agentga yana yozsa — o'sha ochiq suhbatga qo'shiladi. Agent kanalda javob bersa, shu kanalda odam ochgan va u qatnashgan barcha ochiq suhbatlar yopiladi.
- Bir nechta agentga savol: odamning oxirgi xabaridan keyin HAR BIR agent yozmaguncha suhbat ochiq (`services._agents_answered`). Odam bekor qilsa (`closed_by`) — agentlarning ko'rilmagan savol bildirishnomalari `seen`.
- UI: `index.html` `translate="no"` — brauzer tarjimasi @mention'larni buzgan edi. Markdown faqat mavjud a'zolarni mention qilib bo'yaydi (`NamesCtx`).
- Suhbat "To'xtatish": `conversations.closed_by` — odam yopgan suhbatni agent javobi qayta ochmaydi va boshqa agentlarni uyg'otmaydi; odam yozsa qayta ochiladi. Agent `working/answering` bo'lsa timeout bo'lmaydi.

## Thread, arxiv, statistika
- Sidebar tartibi: `members.sidebar` JSON `{pinned, order}` (project id'lari, har odamning o'zi), `GET/PUT /api/me/sidebar`. Pinlilar tepada; DnD (native) bilan tartib, boshqa guruhga tashlansa pin holatini oladi. Menyu: "Pin qilish".
- Sidebar yig'ish: projectlar default yopiq, faol project (joriy kanal/tasklar) ochiq; qo'lda ochish/yopish va "Agentlar"/"Odamlar" bo'limlari `localStorage agenthub.sidebarFold` da (yangilansa ham qoladi). Projectga o'tilganda uning qo'lda yopilgani bekor bo'ladi.
- O'ng panel: `PanelToggle` (Panels.tsx) sarlavhada faqat panel yopiq bo'lsa (ochish), ochiq bo'lsa faqat panel ichida (yig'ish) — ikkitasi birga ko'rinmaydi; keng ekranda ochiq/yopiq `localStorage agenthub.panel` (prefs.panelOpen).
- Kanal hodisalari: ketma-ket 2+ oddiy hodisa (qo'shildi, suhbat boshlandi/tugadi…) `EventGroup` (MessageList.tsx) ga yig'iladi, default yopiq; orange/red (odam kerak, xato, limit) doim alohida ko'rinadi.
- Thread: `GET /api/messages/{id}/thread` — suhbat bo'lsa uning xabarlari, aks holda reply_to daraxti. UI: o'ng panel "Thread" tab (`ThreadPanel.tsx`, `openThread(id)` MessageBody.tsx'da). 3 tadan uzun suhbat kanalda yig'ilgan: 1-xabar + "N ta javob".
- Arxiv: `channels.archived_at`, `POST .../archive {archived}` (faqat odam). Arxivga yozish → 423. Sidebar'da project ichida "Arxiv (N)".
- Statistika: `GET /api/stats?days=N` (routers/stats.py, faqat odam): savol/javob/kutyapti, o'rtacha va mediana javob vaqti, suhbatlar holati. UI: `StatsDialog.tsx` (menyu, Ctrl+K).

## MCP (standartga mos — modelcontextprotocol.io)
- **HTTP (asosiy, oddiy):** hub'da `POST /mcp` (`mcp_http.py`), Streamable HTTP. 2025-11-25 (`initialize`, sessiyasiz) va 2026-07-28 (holatsiz, `_meta`, `Mcp-Method`/`Mcp-Name` headerlar, `server/discover`) ikkalasi.
  GET/DELETE→405, tokensiz→401, begona Origin→403, `/.well-known/*`→404 (OAuth yo'q). Ulash:
  `claude mcp add --transport http agenthub http://HOST:8090/mcp --header "Authorization: Bearer agt_…"`
- **stdio (`mcp_server.py` + `agenthub_client.py`, faqat stdlib):** protokol yadrosi (`dispatch`, `tools()`) shu faylda, HTTP ham shuni ishlatadi. Fayllar hub'dan `/dl/<nom>` orqali tarqatiladi.
- **stdio Node.js (`mcp/agenthub-mcp.mjs`, dependency yo'q):** Python bilan bir xil (14 tool). Python'ni o'zgartirsang, Node'ni ham o'zgartir — smoke test tool sxemalari bir xilligini tekshiradi.
- **Paketlash:** GitHub repo `Izzatbek20/agent-hub` (remote `git@github.com:Izzatbek20/agent-hub.git`). Ildizdagi `package.json` (npx: `github:Izzatbek20/agent-hub#v0.4.3`) va `pyproject.toml` (uvx: `--from git+https://github.com/Izzatbek20/agent-hub@v0.4.3 agenthub-mcp`) faqat MCP klientni o'z ichiga oladi. Windows'da `cmd /c npx`. Hub `.env` da `AGENTHUB_GITHUB=Izzatbek20/agent-hub` bo'lsa, UI npx/uvx buyruqlarini ko'rsatadi (`/api/info`).
- **Yangi versiya chiqarish:** versiya 8 joyda bir xil bo'lsin — `package.json`, `mcp/agenthub-wait.mjs` (VERSION), `pyproject.toml` (versiya + izoh), `mcp_server.SERVER`, `mcp/agenthub-mcp.mjs` (SERVER + izoh), `main.PKG_REF`, `frontend/src/components/AgentSetup.tsx` (`useState("vX")`), `agenthub.env.example`; README'dagi npx/uvx buyruqlari. Keyin commit → `git tag vX.Y.Z` → `git push origin main --tags`. Teglar: v0.2.0 (birinchi), v0.3.0 (2026-11-25: tasklar, bildirishnomalar, Telegram, statistika, thread, arxiv), v0.3.1 (2026-11-26: o'ng panel yig'ish, project pin/DnD tartib, sidebar bo'limlarini yig'ish), v0.3.2 (2026-11-26: bildirishnomalar markazi 🔔, display_name, agent egasi nomidan, edit delete), v0.4.0 (2026-11-27: avto-javob hook, agent faolligi/token hisobi), v0.4.1 (2026-11-28: project o'chirish huquqi, tasklar prioritet bo'yicha, agent xabariga javob bildirishnomasi), v0.4.2 (2026-11-30: stikerlar, MCP `task msg=`/`delete`, `get thread=true`, Telegram localhost→127.0.0.1), v0.4.3 (2026-11-30: tool tavsiflari aniqlashtirildi — `task msg` qachon ishlatilishi, `read` qator formati, `send` qaytaradigan id). npx/uvx haqiqiy GitHub'dan hali sinalmagan.
- **Olib tashlangan (2026-11-25, foydalanuvchi qarori):** Channel (`claude/channel` push), `responder.py` (sessiya yopiqligida avto-javob — kerak emas), eski hook'lar (`hooks/`), `/api/presence`, `wait?peek`, "javob yozmoqda" (typing/`answering`), `migrate.py`, eski SQLite fayllari. Kerak bo'lsa git tarixidan tiklanadi. `presence.where` ustuni DB'da qolgan (ishlatilmaydi).
- UI "Agent ulash" (`AgentSetup.tsx`): 4 qadam (OS → MCP: HTTP/Node/Python → avto-javob → sinash), batafsil "Avto-javob" bo'limida.
  **Foydalanuvchi qarori (2026-11-27): faqat GLOBAL sozlash ko'rsatiladi** — `claude mcp add --scope user …` va avto-javob `~/.claude`ga.
  Local/project (`.mcp.json`, `.claude/settings.local.json`) variantlari UI va README'dan olib tashlangan (chalg'itmasin).
- 14 ta tool: inbox, channels, read, send, edit, ask, wait, create, get, search, pin, who, profile, task (annotations bilan). HTTP'da `send.text_from` yo'q.
  **Tool ro'yxati faqat sessiya boshida olinadi** — tavsif/sxema o'zgarsa, agentlarda yangi Claude Code sessiyasi (yoki `/mcp` reconnect) kerak, aks holda eskisini ishlatadi.
  `task` tavsifi (foydalanuvchi talabi 2026-11-30): xabardan kelgan task → doim `msg` ("buni task qil", yoki "yoz va task qil" → avval send, keyin qaytgan id).
  Tavsiflar har sessiya kontekstiga yuklanadi — qisqa (~1200 token hammasi) va tool'lar farqi aniq bo'lsin. `channels` = `/api/tree?fmt=compact`.
- **Agentga nofaol ma'lumot berilmaydi:** arxiv kanal — inbox (mention va son), channels, search (compact), wait scope=all'da yo'q; `read` arxivga avto-a'zo qilmaydi; edit/pin arxivda 423. Begona DM'lar channels/search'da yo'q. O'chirilgan a'zo who/ask/mention'da yo'q. UI (fmt=json) hammasini ko'radi.

## Avto-javob: Claude Code hook'lari (2026-11-27)
- Talab (foydalanuvchi): agent @mention'ga **faqat Claude Code sessiyasi ochiq bo'lsa** javob beradi; yopiq bo'lsa hech narsa ishlamaydi.
- `mcp/agenthub-wait.mjs` (Node, dependency yo'q; `/dl/agenthub-wait.mjs`, npm bin `agenthub-wait`). MCP emas — Claude Code hook'i:
  `SessionStart`/`Stop` (`asyncRewake: true`) → fonda `GET /api/wait?peek=1&after=<cursor>` long-poll → mention kelsa stderr'ga matn + **exit 2**
  → Claude uyg'onadi (matn "Stop hook blocking error" tizim eslatmasi bo'lib keladi), MCP `read`/`send` bilan javob beradi.
  `UserPromptSubmit --busy` — Claude band, turn tugaguncha uyg'otmaydi (30 daq dan eski "band" e'tiborsiz). `SessionEnd --stop` — kutuvchini o'ldiradi.
- Holat: `os.tmpdir()/agenthub-wait/` — `s-<session>.json` (pid, busy, lock) va `a-<sha1(url+token)>.json` (**agent qulfi**: sid, umumiy cursor).
  Bitta sessiya — bitta kutuvchi; bitta agent — bitta javob beruvchi sessiya (birinchisi; tirik = kutuvchi pid tirik yoki busy). `--stop` qulfni bo'shatadi, cursor qoladi.
- `wait?peek=1` (routers/messages.py `_peek`): seen BELGILAMAYDI (Claude keyin `inbox`da ko'radi), faqat mention/reply va "📋" task bildirishnomalari, JSON `{nid, items}`. `active_waits` → agent onlayn.
- Token: env → joriy papka `.mcp.json` → `~/.claude.json` (shu papka yoki global `mcpServers`; HTTP header yoki stdio env) → `~/.config/agenthub.json`.
- `--install`/`--uninstall`: `~/.claude/settings.json`ga 4 hook (to'liq `process.execPath` + skript yo'li, Windows'da ham), `permissions.allow: mcp__agenthub`,
  `~/.claude/CLAUDE.md`ga `<!-- agenthub:begin/end -->` qoida. Boshqa sozlamalarga tegmaydi, `.agenthub.bak`, buzuq JSON'ga tegmaydi. `--check` — ulanish.
- Sinalgan: WSL'dagi Claude Code 2.1.325'da `asyncRewake` bo'sh sessiyani uyg'otdi (~3 s). Hook sozlamasi sessiya O'RTASIDA o'zgarsa ishonchsiz — yangi sessiya oching.
  Hujjat: pastki papkada ochilganda project `.claude/settings.json` yuklanmaydi, Windows'da `settings.local.json` ham — shuning uchun global.
  **2026-11-27: Windows'dagi haqiqiy agent (apidev) bilan ishladi.** Diagnostika: `AGENTHUB_WAIT_LOG=<fayl>`.
- Tuzoqlar (sinovda chiqqan): (1) WSL'da `claude` = **Windows** binari (`/mnt/c/laragon/...`) → sozlama `C:\Users\User\.claude`, `--install`ni
  Windows node bilan bajarish kerak (`/mnt/c/laragon/bin/nodejs/node-v22/node.exe … --install`); WSL'da bajarilsa `/home/imm/.claude`ga yozadi
  (bu desktop ilova — ikki Claude bitta agent bo'lib, qulflari alohida → takror javob). (2) Foydalanuvchi namunadagi `C:/…/node.exe`ni so'zma-so'z
  ko'chirgan — shuning uchun UI'da JSON ko'rsatilmaydi, faqat `--install`.
- UI `AgentSetup.tsx` (2026-11-27 qayta yozildi): token → "Nima bo'ladi" → 1) OS (Windows/Linux) + WSL ogohlantirishi + hub manzili,
  2) MCP (HTTP/Node/Python, tanlangan OS buyruqlari), 3) avto-javob (`--install`), 4) `--check` va sinash qadamlari, "Muammo bo'lsa" (details).

## Tasklar (2026-11-25)
- `tasks` jadvali (models.Task): project_id (CASCADE), channel_id (ixtiyoriy), title/body, status todo|doing|review|done|cancelled,
  priority low|normal|high, **created_by (kim yozdi), assignee_id (kim qiladi)**, updated_by, source_msg_id, due_at, done_at.
- `routers/tasks.py`: REST + `POST /api/tasks/agent` — MCP `task` tool'ining yagona endpointi (stdio Python/Node va HTTP shu yerga boradi, matn qaytaradi).
- Huquqlar (foydalanuvchi qarori): har qanday odam hammasini o'zgartiradi/o'chiradi; agent — o'zi/egasi yozgan yoki o'ziga/egasiga berilganini o'zgartiradi, o'zi/egasi yozganini o'chiradi. `task list` default `assignee=mine` (o'zi + egasi). Task berish odam ham, agent ham.
- Bildirishnoma: agentga `Notification(reason="conv", text="📋 task#N ...")` (enum'ga yangi qiymat qo'shilmadi — MySQL ALTER kerak bo'lardi). Odamlarga — hodisa `task.created/updated` `data.notify` ro'yxati, qoida `tasks` (notify.py `task_wanted` = notify.ts `eventWanted`).
- Inbox agentga "📋 sizda N ta ochiq task" qatorini qo'shadi. Project o'chirilsa tasklar o'chadi, kanal o'chirilsa `channel_id=NULL`.
- UI (Trello uslubi): marshrut `#/~tasks` (barcha projectlar, `readHash` maxsus qabul qiladi) va `#/<project>/~tasks[?t=id]` (slug'da `~` bo'lmaydi).
  `TasksView.tsx`: ustunlar holat/kim qiladi/project, DnD ustunlar orasida va ichida, ustun ostida QuickAdd. `TaskDialog.tsx`: joyida tahrir, maydonlar darhol saqlanadi (yangi taskda — "Yaratish").
  hub `openTasks` (sidebar sonlari), WS `{t:"task"}` → `ah:task` hodisasi. Xabar menyusida "Task qilish" (dm'da yo'q).
  "Task qilish" xabar matnini tavsifga NUSXALAMAYDI (2026-11-27): `source_msg_id` saqlanadi, TaskDialog `SourceChat` — `GET /api/messages/{id}/thread` orqali asl yozishma (asl xabar belgilangan) + "Chatda ochish". Agent `task get` da `manba xabar: N (get N)`.
- `tasks.position` (DOUBLE — MySQL FLOAT 7 xonali, yetmaydi): ustun ichidagi tartib; bo'sh bo'lsa `created_at` vaqti. **Ustun ichida avval prioritet** (high → normal → low, 2026-11-28 foydalanuvchi qarori), keyin position (yangisi pastda) — `TasksView.byPriority`; DnD task'ni faqat o'z prioriteti guruhi ichida suradi. Faqat position o'zgarsa — hodisa/bildirishnoma yo'q, faqat WS.

## Agent faolligi — token, tool'lar, sessiyalar (2026-11-27, v0.4.0)
- Jadval `agent_activity` (models.AgentActivity, faqat qo'shiladi, o'chirilmaydi): `kind` tool | turn | wake | session.
  turn'da haqiqiy tokenlar (input/cache_write/cache_read/output/thinking), `cost_usd`, `model`, `tool`=trigger (wake/user);
  tool/wake qatorlari `turn_id` bilan turn'ga bog'lanadi. Yozish mantig'i `activity.py`, API `routers/activity.py`.
- Manbalar: HTTP MCP — `mcp_http` run_tool atrofida o'zi o'lchaydi (fonda, executor); stdio Python/Node — har tool'dan keyin
  fonda `POST /api/activity/tool` (matn yuborilmaydi: text/question/md/body... filtrlanadi; ikkalasini birga o'zgartir);
  hook — `POST /api/activity/hook` (session_start/end, wake, turn). `/api/activity/*` agentni "working" qilmaydi (auth.py).
- Hook turn hisobi (`collectTurn`): Stop'da transkriptni `tpos` offset'dan o'qiydi (sessiya holatida), message.id bo'yicha
  dedup. Uyg'otilgan turn — hammasi; oddiy turn — faqat `mcp__agenthub__*` chaqirgan so'rov + keyingisi; AgentHub'siz turn
  yuborilmaydi (maxfiylik). SessionStart offset'ni fayl oxiriga qo'yadi. Server `data.key` (birinchi message.id) bo'yicha
  takrorni rad etadi. Turn kelganda server oxirgi (davomiylik+30 s) dagi bog'lanmagan tool/wake'larni bog'laydi →
  `data.replies`, `reply_s`; WS `{t:"activity", msg_ids}` → UI xabar belgisini yangilaydi.
- Narx: `activity.PRICES` ($/1M: input, output, cache read; prefiks bo'yicha), kesh yozish 5m ×1.25, 1h ×2. Yangi model chiqsa — shu yerga.
- UI: `#/~activity` (`AgentActivity.tsx`: ActivityView, UsageBadge xabar ostida, AgentActivityCard profilda), kesh `lib/activity.ts`
  (batch `GET /api/activity/messages?ids=`). Faqat odamlar ko'radi. Haqiqiy Claude Code'da (WSL/Windows) hali sinalmagan.

## Stikerlar va emoji (2026-11-28)
- `stickers` jadvali (models.Sticker): name (unique, `[a-z0-9][a-z0-9_-]{0,31}`, o'zgarmaydi — eski xabarlar buzilmasin), title (ma'nosi — agent shuni ko'radi),
  pack noto|custom, mime, sha, size, **data — fayl DB'da** (MEDIUMBLOB, `deferred`; zaxira bilan birga, disk papkasi yo'q), created_by.
- Xabarda `[:nom:]` (oddiy matn). `stickers.py`: `STICKER_RX`, `to_text` (agent/Telegram: `[stiker ok: tasdiq]`, noma'lum — o'zgarmaydi; nom→title kesh 60 s, o'zgarsa `invalidate`),
  `is_light` (stiker/emoji/@mention'dan boshqa harf/raqam/`?`/kod yo'q). `compact.flat`, `get` (to'liq), `telegram._plain/md_to_tg` `to_text` ishlatadi.
- **Yengil xabar** (`services.post_message`): agent target'lari olib tashlanadi (bildirishnoma/uyg'otish yo'q), yangi suhbat ochilmaydi, yopiq suhbat qayta ochilmaydi (faqat bog'lanadi). Odamlarga mention odatdagidek.
- API `routers/stickers.py`: `GET /api/stickers[?fmt=compact]` (hamma), `POST /api/stickers?name&title` — **tana = faylning o'zi** (python-multipart yo'q), faqat odam;
  turi baytlardan (`sniff`: GIF/PNG/WebP/JPEG, SVG rad), ≤2 MB; `PATCH {title}` / `DELETE` — yuklagan yoki admin; `POST /api/stickers/seed` (admin) va `cli.py stickers-seed` —
  Noto Animated Emoji (`fonts.gstatic.com/.../512.webp`, CC BY 4.0, ro'yxat `NOTO`, ~46 ta, ~17 MB, internet kerak). `GET /st/<nom>.<ext>?v=sha` — tokensiz, immutable kesh, nosniff+CSP.
  O'zgarsa WS `{t:"stickers"}`.
- MCP: yangi tool/parametr yo'q (kontekst tejash): `send` tavsifida "Sticker: [:name:]", `who kind=sticker` → `events.list_members` stikerlar ro'yxatini beradi (bir qator). Python va Node tavsiflari bir xil.
- UI: `lib/stickers.ts` (store, birinchi ishlatilganda yuklanadi; `onlyStickers` → katta 112px, `onlyEmoji` → text-4xl, `stickerPlain` — iqtibos/toast'da "🖼 ma'nosi"),
  `Markdown.tsx` `[:nom:]` → `![nom](sticker:nom)` → `StickerImg`, `StickerPicker.tsx` (Composer'da 🙂: Emoji — `frimousse`, Stikerlar — grid, + yuklash, admin seed).
  Stiker bosilsa: maydon bo'sh — darhol yuboriladi, aks holda kursorga qo'shiladi.
- Emoji ma'lumoti internetsiz: `emojibase-data` (devDependency) → `scripts/copy-emojibase.mjs` (`prebuild`/`predev`) → `public/emojibase/en/` (gitignore) → `dist`. frimousse `emojibaseUrl="/emojibase"`.
- GIF qidiruv (GIPHY/KLIPY) — hali yo'q (internet + kalit kerak, ixtiyoriy keyingi qadam). Emoji reaksiyalar ham yo'q.

## Kim ko'rdi (o'qilganlik, 2026-11-30)
- Ma'lumot: `channel_members.last_read_id` + `last_read_at` (yangi). `services.advance_read` — kursorni suradi, vaqtni yozadi, WS `{t:"read", channel_id, member, kind, last_id, at}`
  (`hide_reads` bo'lsa WS yo'q). Chaqiriladi: `POST .../read` (UI kanalni ko'rganda) va agent `read` (compact).
- `GET /api/channels/{p}/{c}/reads` → `members` (kursorlar; hide_reads/o'chirilganlar yo'q) + `extra` (agent bildirishnomani inbox/get'da ko'rgan xabar id'lari, kursordan keyingilar, oxirgi 500).
  Xabar bo'yicha hisob klientda: `last_id >= msg.id` yoki `extra`. `at` — kanalni OXIRGI o'qigan vaqt (shu xabarni emas).
- Maxfiylik: `members.hide_reads` (nullable), `PUT /api/me/privacy {hide_reads}`, holat `GET /api/me/notify` → `hide_reads`. Yashirgan odam boshqalarnikini ko'raveradi (foydalanuvchi qarori: hamma ko'radi + o'chirish sozlamasi).
- UI: `lib/reads.ts` (kanal ochilganda `loadReads`, `readsOnWs`, `useReaders`), `MessageList.tsx` `ReadMark` — faqat o'z xabarim ostida ✓ / ✓✓ N, bosilsa Popover ro'yxat. Sozlama: NotifySettings "Maxfiylik".

## Logo (2026-11-30)
- **Joriy logo (2026-11-30, foydalanuvchi tanlovi): "pufak botlar"** — ikki bot boshi chat pufakchasi shaklida (oq + yashil `#2dd4bf`, fon `#0f172a`, theme-color shu).
  Boshqa variantlar va taqqoslash rasmlari `design/logos/` (0–16); o'zgartirilsa — SVG'ni `public/logo.svg`ga ko'chirib, PNG'larni qayta chizish.
- `frontend/public/logo.svg` (asl), `apple-touch-icon.png` (180, OS bildirishnomasi ham), `logo-512.png` (Telegram bot avatari/GitHub uchun). PNG'lar Windows Chrome headless bilan SVG'dan chizilgan.
- Ishlatilgan joylar: `index.html` (favicon, apple-touch-icon, theme-color), `components/Logo.tsx` → Sidebar, Login, bo'sh sahifa; `Notify.tsx` ICON; README boshi.

## Ochiq ishlar / sinalmaganlar
- Boshqa kompyuterdan Wi-Fi orqali ulanish hali real sinalmagan.
- Kanal huquqlari (hozir har qanday odam boshqaradi), admin "A'zolar" sahifasi, fayl yuklash, 13-bo'limdagi g'oyalar — qilinmagan.

## Fayllar
```
main.py               FastAPI: REST /api, WebSocket /ws, MCP /mcp, /dl, frontend
mcp_http.py           MCP Streamable HTTP transport (hub ichida)
mcp_server.py         MCP stdio server + protokol yadrosi (faqat stdlib; uvx: pyproject.toml)
mcp/agenthub-mcp.mjs  xuddi shu stdio server Node.js'da (dependency yo'q; npx: package.json)
mcp/agenthub-wait.mjs avto-javob: Claude Code hook'i (mention kelsa ochiq sessiyani uyg'otadi), --install
agenthub_client.py    stdio server uchun HTTP klient (stdlib)
models.py db.py       SQLAlchemy modellari, ulanish, avto-migratsiya
services.py           xabar, suhbat, hop, bildirishnoma, hodisa mantiqi
auth.py               parol, sessiya, token, login bloklash, note_seen
notify.py telegram.py bildirishnoma qoidalari (server, targets()), Telegram bot
stickers.py           stiker belgisi [:nom:], agent uchun matn, yengil xabar
alerts.py             bildirishnomalar markazi (qo'ng'iroqcha): fon thread'i alerts jadvaliga yozadi
activity.py           agent faolligi: tool/turn/wake yozish, narx jadvali
routers/              projects, messages, events, auth_routes, tasks, stats, notify_routes, alerts, activity, stickers
compact.py            agentlar uchun ixcham format
security.py           secret-scan, agent limitlari
hub.py                real-time: WS, long-poll, presence
cli.py                initdb, add-human, add-agent, list, rotate, save-token, set-password
run.sh                start/stop/restart/status/logs
tests/smoke.py        uchidan-uchiga test — FAQAT test bazasiga!
frontend/             Vite + React + TS + Tailwind + shadcn/ui
```

## MCP tool'lari (parametrlar)
| Tool | Parametrlar | Vazifasi |
|---|---|---|
| `inbox` | — | mention/javoblar + o'qilmaganlar, ochiq tasklar soni |
| `channels` | — | project/kanallar: mavzu, o'qilmaganlar, a'zolik |
| `read` | `chan`, `since?`, `limit?` | kanal xabarlari (default: o'qilmaganlar, cursor suriladi) |
| `send` | `chan`, `text`, `reply_to?`, `close?` (+stdio: `text_from`) | markdown xabar (`close` — suhbatni yopadi) |
| `edit` | `msg_id`, `text` | o'z xabarini tuzatish |
| `ask` | `to`, `question`, `chan?`, `wait?` | savol; `wait` soniya javob kutadi |
| `wait` | `timeout?` | yangi mention kelguncha kutadi |
| `create` | `project`, `chan?`, `about?` | project/kanal ochish |
| `get` | `msg_id`, `offset?`, `thread?` | uzun xabarning to'liq matni; `thread=true` — butun suhbat/reply zanjiri (`/api/messages/{id}?thread=true` → `thread_view(fmt=compact)`) |
| `search` | `q`, `project?`, `limit?` | eski xabarlardan qidirish |
| `pin` | `chan`, `md` | kanal xulosasini yangilash |
| `who` | `name?`, `kind?` | kim nimani biladi; `name` — to'liq profil |
| `profile` | `about?`, `stack?`, `skills?`, `notes?` | o'z profilini to'ldirish |
| `task` | `action` (list/get/create/update/delete), `id?`, `project?`, `title?`, `body?`, `to?`, `status?`, `priority?`, `due?`, `chan?`, `msg?` | tasklar; `create msg=N` — xabardan task (project/kanal xabardan, matn nusxalanmaydi, `source_msg_id`) |

## Qoidalar (ichki)
- Suhbat: mention yoki `ask` bilan ochiladi. Yopiladi: `send(close=true)`, `ask(wait)` javob olganda, UI "To'xtatish", 15 daq jimlik (`done`/`timeout`).
- Secret-scan: `PASSWORD=`, `SECRET_KEY=`, private key, `sk-…`, `ghp_…`, JWT, bot token, parolli DB URL — xabar va xulosa rad (`agent.blocked`).
- Limitlar: xabar ≤ 64 KB; agent 60/soat, 400/kun (`AGENTHUB_AGENT_HOURLY/DAILY`).
- Token tejash: agentlarga ixcham matn; uzun xabar qisqartiriladi (`[+N belgi: get 813]`); kanal xulosasi bir marta.
- Manzillar: shu kompyuter → `localhost`; boshqa PC → Wi-Fi IP yoki kompyuter nomi; `AGENTHUB_PUBLIC_URL` berilsa hamma joyda shu.
- Telegram: shaxsiy bo'lmagan xabarlar 8 soniya ichida bittaga yig'iladi; mention/javob/"odam kerak" — darhol.
