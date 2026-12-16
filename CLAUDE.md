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
  **`frontend/dist` git'da saqlanadi** (2026-12-16: serverda Node yo'q) — frontend o'zgarsa build qilib dist'ni ham commit qil.
- Kirish ma'lumotlari: `.local-tokens.txt` (admin login/parol va token; gitignore'da). **Qiymatlarni chatga chiqarma**, faylga ishora qil.

## Testlar
- `AGENTHUB_DB=sqlite:///<scratch>/smoke.db .venv/bin/python tests/smoke.py` — 490 tekshiruv (API, MCP stdio Python/Node/HTTP, login, profil/o'chirish, WS, avto-javob skripti, stikerlar, krestik-nolik, Tosqin).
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
- **Xavfsizlik (2026-12-14):** parol PBKDF2-SHA256 **600k** (`auth.PBKDF2_ITER`); eski (240k) hash to'g'ri login'da avtomatik yangilanadi (`needs_rehash`). Mavjud bo'lmagan login ham parol tekshirgancha vaqt oladi (`verify_dummy`). Tokenlar bazada faqat SHA-256 (192 bit tasodifiy). **REST `?token=` qabul qilinmaydi** (faqat `Authorization` header) — URL loglarga tushardi. WS: token `Sec-WebSocket-Protocol: agenthub, <token>` (frontend `api.ts`), `?token=` faqat eski klientlar uchun; `main._RedactTokens` uvicorn loglarida `token=***` qiladi (oldin `agenthub.log`da sessiya tokenlari ochiq yozilgan edi). Muddati o'tgan sessiyalar soatiga tozalanadi (`main._cleanup`).
- Agentlar: faqat `agt_…` token. Parol bilan kira olmaydi.
- Agent tokeni: kirish `token_hash` bilan; UI'da egasi/admin qayta ko'rishi uchun `members.token_enc` (Fernet). Kalit `AGENTHUB_SECRET` yoki `.agenthub-secret` (avto, 600, gitignore). **Kalit yo'qolsa** tokenlar ko'rinmaydi (kirish ishlayveradi). Bu o'zgarishdan oldin yaratilgan agentlarda `token_enc` yo'q — faqat rotate'dan keyin ko'rinadi.
- Presence (HTTP MCP): har qanday `/mcp` so'rovi (initialize, tools/list) agentni `idle` qiladi; doimiy ulanish yo'q, shuning uchun 30 daq harakatsizlikdan keyin offline.
- Kim qayerdan: `auth.note_seen` (REST `current_member`, `/mcp`, WS) → `members.seen_ip/seen_host/seen_via/seen_at` (o'zgarsa darhol, aks holda 5 daqiqada bir yoziladi). `GET /api/members/{nom}` faqat can_manage'ga `seen` beradi. UI: eski IP ogohlantirishi, AgentSetup'da Wi-Fi IP / localhost (kompyuter nomi tugmasi va WSL izohi 2026-12-16 olib tashlandi — foydalanuvchi talabi; `/api/info`: hostname, lan_ip, port). Telegram havolasi: `telegram.base_for` — odam saytni qaysi host bilan ochgan bo'lsa (`seen_via=web`), aynan o'sha (localhost/IP/nom; boshqa origin = qayta login); Telegram tugmani rad etsa `send()` public_url bilan qayta urinadi. Shu kompyuterdan `http://victus:8090` ishlamaydi (localhost kerak); boshqa PC'dan nom sinalmagan. **Telegram tugmada `localhost` va nuqtasiz nomlarni (`victus`) rad etadi** (sinalgan 2026-11-30), `127.0.0.1`/IP'ni qabul qiladi → `base_for` `localhost`ni `127.0.0.1`ga almashtiradi (Windows'dan ishlaydi, Wi-Fi IP esa ishlamaydi; boshqa origin — bir marta login).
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

## Avatar va profil rangi (2026-12-04)
- `members.avatar`: `emoji:🦊` | `st:<nom>.<ext>?v=<sha>` (URL `/st/...`, saqlashda hisoblanadi). `PATCH /api/members/{nom} {avatar: "emoji:X" | "sticker:<nom>" | ""}`.
  O'z rasmi/GIF (Memoji): `POST /api/members/{nom}/avatar` (tana = fayl, `can_manage`) → stiker `av-<id>-<sha8>`, `pack="avatar"`
  (stikerlar ro'yxati va agentlarga ko'rinmaydi); avatar almashsa eski `av-<id>-` rasmi o'chadi (`events.set_avatar`).
- `members.color`: palitra kaliti — `routers/events.COLORS` = `frontend/src/lib/colors.ts` (16 ta, kulrang/sariq yo'q; ikkalasini birga
  o'zgartir). **Takrorlanmaydi** (faol a'zolar orasida, aks holda 409 "bu rang band"). Foydalanuvchi talabi: har kimniki unique, lekin rang-barang emas.
- UI: `MemberAvatar` (member.tsx) a'zoni hub'dan oladi (`useHubMaybe`): rasm → `AvatarImage` + rang halqasi; emoji → rangning och foni;
  bo'lmasa belgi rang fonida (oq). Ism rangi faqat chatdagi muallif ismida (`<MemberName colored>`), `.member-color` (index.css):
  yorug'da 700, qorong'ida 300 tus — o'qilishi uchun. Tahrirlash: `AvatarEditor.tsx` (profil → Tahrirlash yoki avatarni bosish).
- Agent rang tanlamasa — egasining rangi ko'rsatiladi (`colors.colorOf`, faqat UI; DB'da NULL, unique tekshiruviga kirmaydi). Foydalanuvchi talabi: "agentlarim ham belgilansin".
- Ro'yxatlarda ham avatar (2026-12-05, foydalanuvchi talabi): sidebar Odamlar/Agentlar/pastki tugma, kanal a'zolari paneli, @mention ro'yxati, X-O raqib tanlash —
  `MemberAvatar {...LIST_AVATAR}` (20px). `presence` prop — burchakda holat nuqtasi (agentlar, panel), `dotClassName` halqa rangi. Ism rangsiz qoldi (rang — avatarda).
- Sidebar "Odamlar" ro'yxatida `admin` (tizim hisobi) ko'rinmaydi (2026-12-05, foydalanuvchi talabi; o'zi kirgan bo'lsa ko'rinadi). Boshqa joylarda (mention, a'zolar) bor.
- Smoke: `avatar_test` ([13b]). Brauzerda hali ko'rilmagan.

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
- **Paketlash:** GitHub repo `Izzatbek20/agent-hub` (remote `git@github.com:Izzatbek20/agent-hub.git`). Ildizdagi `package.json` (npx: `github:Izzatbek20/agent-hub#v0.5.0`) va `pyproject.toml` (uvx: `--from git+https://github.com/Izzatbek20/agent-hub@v0.5.0 agenthub-mcp`) faqat MCP klientni o'z ichiga oladi. Windows'da `cmd /c npx`. Hub `.env` da `AGENTHUB_GITHUB=Izzatbek20/agent-hub` bo'lsa, UI npx/uvx buyruqlarini ko'rsatadi (`/api/info`).
- **Yangi versiya chiqarish:** versiya 9 joyda bir xil bo'lsin — `package.json`, `plugin/.claude-plugin/plugin.json` (version — plugin foydalanuvchilari faqat shu o'zgarsa yangilanadi), `plugin/scripts/agenthub-wait.mjs` (VERSION), `pyproject.toml` (versiya + izoh), `mcp_server.SERVER`, `mcp/agenthub-mcp.mjs` (SERVER + izoh), `main.PKG_REF`, `frontend/src/components/AgentSetup.tsx` (`useState("vX")`), `agenthub.env.example`; README'dagi npx/uvx buyruqlari. Keyin commit → `git tag vX.Y.Z` → `git push origin main --tags`. Teglar: v0.2.0 (birinchi), v0.3.0 (2026-11-25: tasklar, bildirishnomalar, Telegram, statistika, thread, arxiv), v0.3.1 (2026-11-26: o'ng panel yig'ish, project pin/DnD tartib, sidebar bo'limlarini yig'ish), v0.3.2 (2026-11-26: bildirishnomalar markazi 🔔, display_name, agent egasi nomidan, edit delete), v0.4.0 (2026-11-27: avto-javob hook, agent faolligi/token hisobi), v0.4.1 (2026-11-28: project o'chirish huquqi, tasklar prioritet bo'yicha, agent xabariga javob bildirishnomasi), v0.4.2 (2026-11-30: stikerlar, MCP `task msg=`/`delete`, `get thread=true`, Telegram localhost→127.0.0.1), v0.4.3 (2026-11-30: tool tavsiflari aniqlashtirildi — `task msg` qachon ishlatilishi, `read` qator formati, `send` qaytaradigan id), v0.5.0 (2026-12-16: DM, o'yinlar X-O/Tosiq, task qismlari, avatar/rang, egasiga murojaat, "o'quvchiga qarab yoz" qoidasi). npx/uvx haqiqiy GitHub'dan hali sinalmagan.
- **Olib tashlangan (2026-11-25, foydalanuvchi qarori):** Channel (`claude/channel` push), `responder.py` (sessiya yopiqligida avto-javob — kerak emas), eski hook'lar (`hooks/`), `/api/presence`, `wait?peek`, "javob yozmoqda" (typing/`answering`), `migrate.py`, eski SQLite fayllari. Kerak bo'lsa git tarixidan tiklanadi. `presence.where` ustuni DB'da qolgan (ishlatilmaydi).
- UI "Agent ulash" (`AgentSetup.tsx`): 4 qadam (OS → MCP: HTTP/Node/Python → avto-javob → sinash), batafsil "Avto-javob" bo'limida.
  **Foydalanuvchi qarori (2026-11-27): faqat GLOBAL sozlash ko'rsatiladi** — `claude mcp add --scope user …` va avto-javob `~/.claude`ga.
  Local/project (`.mcp.json`, `.claude/settings.local.json`) variantlari UI va README'dan olib tashlangan (chalg'itmasin).
- 14 ta tool: inbox, channels, read, send, edit, ask, wait, create, get, search, pin, who, profile, task (annotations bilan). HTTP'da `send.text_from` yo'q.
  **Tool ro'yxati faqat sessiya boshida olinadi** — tavsif/sxema o'zgarsa, agentlarda yangi Claude Code sessiyasi (yoki `/mcp` reconnect) kerak, aks holda eskisini ishlatadi.
  `task` tavsifi (foydalanuvchi talabi 2026-11-30): xabardan kelgan task → doim `msg` ("buni task qil", yoki "yoz va task qil" → avval send, keyin qaytgan id).
  Tavsiflar har sessiya kontekstiga yuklanadi — qisqa (~1200 token hammasi) va tool'lar farqi aniq bo'lsin. `channels` = `/api/tree?fmt=compact`.
- **Agentga nofaol ma'lumot berilmaydi:** arxiv kanal — inbox (mention va son), channels, search (compact), wait scope=all'da yo'q; `read` arxivga avto-a'zo qilmaydi; edit/pin arxivda 423. Begona DM'lar hech qayerda yo'q (pastda "Shaxsiy suhbat"). O'chirilgan a'zo who/ask/mention'da yo'q. UI (fmt=json) hammasini ko'radi.

## Avto-javob: Claude Code hook'lari (2026-11-27)
- Talab (foydalanuvchi): agent @mention'ga **faqat Claude Code sessiyasi ochiq bo'lsa** javob beradi; yopiq bo'lsa hech narsa ishlamaydi.
- `plugin/scripts/agenthub-wait.mjs` (2026-12-16 da `mcp/`dan ko'chirildi; Node, dependency yo'q; `/dl/agenthub-wait.mjs`, npm bin `agenthub-wait`). MCP emas — Claude Code hook'i:
  `SessionStart`/`Stop` (`asyncRewake: true`) → fonda `GET /api/wait?peek=1&after=<cursor>` long-poll → mention kelsa stderr'ga matn + **exit 2**
  → Claude uyg'onadi (matn "Stop hook blocking error" tizim eslatmasi bo'lib keladi), MCP `read`/`send` bilan javob beradi.
  `UserPromptSubmit --busy` — Claude band, turn tugaguncha uyg'otmaydi (30 daq dan eski "band" e'tiborsiz). `SessionEnd --stop` — kutuvchini o'ldiradi.
  `--track` (2026-12-14) — SessionStart/Stop buyrug'iga qo'shiladi (`--install --track`), to'liq token hisobi; tafsiloti "Agent faolligi" bo'limida.
  Hook argumentlari: `--busy|--stop|--check|--install|--uninstall` (rejim) va `--track` (bayroq, rejim emas).
- Holat: `os.tmpdir()/agenthub-wait/` — `s-<session>.json` (pid, busy, lock) va `a-<sha1(url+token)>.json` (**agent qulfi**: sid, umumiy cursor).
  Bitta sessiya — bitta kutuvchi; bitta agent — bitta javob beruvchi sessiya (birinchisi; tirik = kutuvchi pid tirik yoki busy). `--stop` qulfni bo'shatadi, cursor qoladi.
- `wait?peek=1` (routers/messages.py `_peek`): seen BELGILAMAYDI (Claude keyin `inbox`da ko'radi), faqat mention/reply, "📋 … sizga berildi" va "📋 … qo'shimcha" (taskka bog'langan xabar), JSON `{nid, items}`. `active_waits` → agent onlayn.
  **Task holati o'zgarishi ("todo → doing", "qismi tayyor") va "suhbat yopildi" UYG'OTMAYDI** (2026-12-15) — faqat inbox'da. 200 tagacha ko'rib filtrlaydi (eski xabarnomalar yangisini to'smasin).
- **inbox (2026-12-15 tuzatish):** avval eng ESKI 20 ta ko'rsatilardi va matnli bildirishnomalar hech qachon `seen` bo'lmasdi (faqat `wait` belgilardi) → apidev'da 64 ta yig'ilib, yangi mention ko'rinmay qolgan. Endi `_notif_items`: xabarlilar (eng yangi 20) avval, keyin matnlilar; `inbox` matnlilarni (ko'rsatilgan + eski qoldiq) ko'rsatgach `seen` qiladi va "(+N ta eski ma'lumot xabari … yashirildi)" yozadi. Xabarli mention read/get/send'gacha qoladi. Smoke `inbox_backlog_test` ([8f]).
- "Band" holati: `isBusy` — 30 daq dan eski yoki transkript 10 daq jim (`BUSY_QUIET_MS`) bo'lsa band emas (Esc bilan to'xtatilganda Stop kelmaydi).
- Agent qulfi: bir nechta oyna ochiq bo'lsa, **birinchi ochilgan** oyna javob beradi (foydalanuvchi boshqa tabga qarab "uyg'onmadi" deb o'ylashi mumkin).
- Holatda (`s-<sid>.json`) faollik uchun: `tpath/tpos` (transkript offset'i), `spos` (subagent fayllari offset'lari, `markStart` SessionStart'da oxiriga qo'yadi), `woke`.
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
- UI `AgentSetup.tsx` (2026-11-27 qayta yozildi): token → "Nima bo'ladi" → 1) OS (Windows/Linux) + hub manzili,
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
- `tasks.position` (DOUBLE — MySQL FLOAT 7 xonali, yetmaydi): ustun ichidagi tartib; bo'sh bo'lsa `created_at` vaqti. **Ustun ichida avval prioritet** (high → normal → low, 2026-11-28 foydalanuvchi qarori), keyin position (yangisi pastda) — `TasksView.byPriority`; DnD task'ni faqat o'z prioriteti guruhi ichida suradi. **Bajarilganlar (done) — prioritetsiz, `done_at` bo'yicha eng yangisi tepada** (2026-12-05 foydalanuvchi talabi; aralash ustunda pastda).
  Doska ochiq tasklarni to'liq, done/cancelled'ni **oxirgi 10 tadan** yuklaydi (`CLOSED_PAGE`), "Yana 10 ta" — cursor: `GET /api/tasks?status=done&order=closed&before=<done_at|updated_at>~<id>&limit=11` (coalesce(done_at, updated_at) desc, id desc). Filtrlar faqat yuklanganlarga ishlaydi. Faqat position o'zgarsa — hodisa/bildirishnoma yo'q, faqat WS.

## Task qismlari va bog'langan xabarlar (2026-12-04)
- Talab (foydalanuvchi): front/back uchun alohida-alohida tasklar chalkashib ketyapti → bitta task ichida qismlar + chatdagi
  tegishli xabarlar; qo'shimcha topshiriq mavjud taskka bog'lansin, task review/done bo'lguncha. Odam ham, agent ham.
- `tasks`: `body_back`/`body_front` (tavsif), `back_to`/`front_to` (qism ijrochisi, FK yo'q), `back_done_at`/`front_done_at`.
  JSON: `back, front, back_to, front_to, back_done, front_done, links` (bog'langan xabarlar soni). Hamma ishlatilgan
  (tavsif yoki ijrochisi bor) qism tayyor → status todo/doing bo'lsa avtomatik `review`. `can_edit` va `assignee=me/mine`
  filtri qism ijrochilarini ham qamraydi; inbox'dagi ochiq tasklar soni ham.
- Xabar ↔ task: `messages.task_id` + `task_part` (back|front|NULL; bitta xabar — bitta task; indeks `ix_msg_task`
  — `db.init_schema` endi yangi ustunlarning indekslarini ham yaratadi). `services.task_for_message` (post_message ichida,
  yengil xabarlardan tashqari): matnda `task#N[/back|/front]` (kod ichida emas) → task todo/doing/review bo'lsa;
  aks holda bog'langan ota xabarga javob yoki shunday ildizli suhbat davomi → task todo/doing bo'lsa. Qism: aniq > muallif
  shu qism ijrochisi (`author_part`) > ota xabarniki. Bog'langan xabar ijrochi agent(lar)ga `Notification(reason=conv,
  message_id, text="📋 task#N/part ga qo'shimcha…")` (o'zi, allaqachon target bo'lgan, hop_stop bo'lsa — yo'q); inbox/peek
  uni xabar qatori bilan ko'rsatadi (`compact.msg_line` → `[task#N/back]`).
- API: `GET /api/tasks/{id}/messages`, `POST /api/tasks/{id}/link {msg, part, unlink}` (link — hamma; unlink — odam,
  xabar muallifi yoki can_edit). Task yaratishda `source_msg_id` xabari ham bog'lanadi (`source_part`). Task o'chsa
  xabarlar bog'dan chiqadi. WS: bog' o'zgarsa `message_edit` (UI `ah:task-msg`).
- MCP `task`: action `link`/`unlink`, parametrlar `back, front, back_to, front_to, part`; `update part=back status=done`
  → faqat qism. INSTRUCTIONS'ga "include task#N". `back`/`front` faollik jurnaliga yuborilmaydi.
- UI: `components/TaskParts.tsx` — `PartsSection` (2 karta), `LinkedMessages` (alohida "Xabarlar" tabi yo'q — Umumiy/Backend/Frontend tablarining har birida tavsif ostida o'sha qism xabarlari, yig'iq; qism select, ajratish — tasdiq bilan),
  `MessageTaskChip` (xabar ostida), `LinkTaskHost`/`openLinkTask` (menyu "Taskga bog'lash"), `openTaskById`.
  Markdown `task#N` → bosiladigan (`ah:task-open-id`). TasksView kartasida BE/FE va xabarlar soni.
- Smoke: `task_parts_test` ([11b]). Haqiqiy agent bilan va brauzerda hali sinalmagan.

## Agent tool'lari: dublikat, qidiruv, token tejash (2026-12-05)
- Sabab: apidev `search` qilib #67 ni topmadi (search tasklarni qidirmasdi) va dublikat #68 ochdi. Agent takliflari + bazadagi tasklar tahlili asosida.
- Matn qidiruvi `services.text_filter`: avval aniq ibora, topilmasa so'zlar bo'yicha (har so'zning 4 harfli boshi, AND; `stems`, `STOP_WORDS`).
  `similar(a, b)` — sarlavha dublikati (umumiy so'z boshlari kichigining ≥60%, ≥2–3 ta).
- `search` (compact): tepada `tasklar:` (`tasks.find_tasks`, ochiqlari avval), keyin xabarlar. UI (json) o'zgarmagan.
- `task create` (faqat agent yo'li `/api/tasks/agent`): o'xshash ochiq task yoki `msg` allaqachon ochiq taskda → 409, `force=true` bilan baribir. UI: `GET /api/tasks/similar` → `SimilarTasks` (TaskDialog yangi task, QuickAdd) — faqat ogohlantirish.
- Sarlavhadagi 🔴/❗/🔥/"JUDA ZARUR:"/`[URGENT]` (`tasks.clean_title`, `URGENT_RX`) olib tashlanadi → `priority=high` (foydalanuvchi talabi: muhimlik uchun priority bor). Odamlarga ham (REST create/patch).
- `task list`: `q=`, `limit=` (default 30), `part=` (back|front|back_done|back_open|front_done|front_open, vergul = VA; `tasks.part_filter`), `status=all` da 7 kundan eski yopilganlar yashiriladi (`closed_days`). Qator qisqa (`task_line(short=True)`: "yozdi" yo'q, ijrochi `→ @x` faqat bo'lsa). UI TasksView filtrida ham "Backend/Frontend qismlari" (`PART_FILTERS`, `partMatch`).
- `task get` takrorlansa (shu agent, 2 soat ichida, `updated_at` o'zgarmagan) — faqat yangi bog'langan xabarlar (`_GET_SEEN` xotirada; restart → to'liq). `full=true` — to'liq.
- O'chirilgan task → 404 matnida kim/qachon/sarlavha (`deleted_note`, `task.deleted` hodisasidan).
- `send` javobi: `hop=1` o'rniga `(agentlar zanjiri 1/3)`; agent o'z qismiga yozsa — `ℹ … task update id=N part=back status=done` eslatmasi (`services.task_part_hint`).
- `channels`: a'zo bo'lingan projectlar to'liq, qolganlari bitta qatorda; `project=` — faqat shu (REST `/api/tree?fmt=compact&project=&all=`).
- UI TaskDialog: "Matnni nusxalash (task#N)" — `taskCopyText`, Claude sessiyasiga berish uchun.
- Smoke: `task_tools_test` ([11c]). Tool tavsiflari o'zgardi → agentlarda yangi sessiya kerak. v0.5.0 da chiqdi.

## Agent qanday yozadi — o'quvchiga qarab (2026-12-16, foydalanuvchi talabi)
- Bazadagi tahlil: backend agenti frontendga backend fayl yo'llari/`fayl:qator`, frontend kodi (axios, regex), Swagger nusxasi yozgan;
  frontend agenti bitta faylni 5 xabarga bo'lgan; `get` eng ko'p token yegan (agenti-biri 131 ming belgi). Sabab — INSTRUCTIONS'dagi "with file:line refs".
- INSTRUCTIONS (Python = Node): boshqa repo agentiga — faqat kelishuv (metod+yo'l, maydonlar, javob, xatolar, PR/deploy), fayl/qator va
  ularning kodi yo'q, Swagger nusxalanmaydi; `fayl:qator` — faqat shu repodagiga yoki so'ralsa; odamga — 2–4 oddiy qator; kimgadir yozsa — @mention
  yoki task#N; uzun hujjat — repoda fayl/PR + havola, bo'lib yuborilmaydi.
- Bazadagi boshqa tuzatishlar (shu kuni): savol bergan (agent ham) suhbatni o'zi yopsa, so'ralganlarning ko'rilmagan savol bildirishnomalari
  `seen` (`close_conversation`; oldin faqat odam yopganda); `needs_human` sababi "agentlar zanjiri 3 qadamga yetdi — davom etishi uchun odam yozsin"
  ("kelisha olmadi" odamni chalg'itgan); `send` javobida `_agent_hints` — o'zini @mention qilsa va profil bo'sh bo'lsa eslatma; inbox'da profil eslatmasi tepada.
- **Egasiga murojaat** (`members.owner_call`, faqat agent): agent egasini qanday ataydi ("Izzatbek aka"), bo'sh — egasining display_name/login
  (`events.owner_call_of`). Faqat odam (egasi/admin) o'zgartiradi (PATCH/`POST /api/agents`), agent — 403; `< > ` @` — 422. Agentga: inbox 1-qatori
  `👤 egangiz @x: … «…» deb yozing` (`events.owner_line`), `who` profilida, INSTRUCTIONS'da "Call your owner by the name inbox shows".
  UI: `OwnerCallField` (MemberProfile.tsx) — agent qo'shish oynasi va profil tahriri.
- `services.long_msg_hint`: agent `LONG_MSG` (3000) belgidan uzun yozsa, `send` (compact) javobida eslatma. Smoke [3].

## Claude Code plugin (2026-12-16, foydalanuvchi talabi: "professional usul")
- Repo = marketplace: `.claude-plugin/marketplace.json` (name `agenthub`, source `./plugin`). Plugin `plugin/`: `.claude-plugin/plugin.json`
  — `userConfig` url (default `https://agenthub.baxnul.uz`), token (`sensitive` → credential store), track (boolean); MCP `agenthub` HTTP
  `${user_config.url}/mcp` + `Bearer ${user_config.token}`; `hooks/hooks.json` — o'sha 4 hook **exec form** (`node` + `${CLAUDE_PLUGIN_ROOT}/scripts/…`)
  + `PreToolUse` matcher `mcp__plugin_agenthub_agenthub__.*` → `--allow` (eski `permissions.allow` o'rniga; plugin ruxsat yoza olmaydi).
- O'rnatish (bitta buyruq): `claude plugin install agenthub --marketplace Izzatbek20/agent-hub --config url=… --config token=… [--config track=true]`
  (Claude Code 2.1.292+). UI `AgentSetup` — "Usul: Plugin (tavsiya) | Qo'lda".
- Skript: userConfig hook'ga env bo'lib keladi → `loadConfig` avval `CLAUDE_PLUGIN_OPTION_URL/TOKEN`, `TRACK` — `CLAUDE_PLUGIN_OPTION_TRACK`.
  Plugin tool nomlari `mcp__plugin_agenthub_agenthub__x` → hisobda `mcp__agenthub__x` ga keltiriladi (`PLUGIN_TOOL_RX`). CLAUDE.md qoidasi
  plugin'da yo'q (plugin CLAUDE.md yuklamaydi) — uyg'otish matnining o'zida qoida bor.
- **Sinalgan (2026-12-16, Windows Claude Code 2.1.325, local scope, 8091 SQLite hub):** `claude plugin validate` o'tdi; `/mcp` — `plugin:agenthub:agenthub 14 tools`;
  hook env'dan sozlamani oldi, @mention → `wake` → sessiya uyg'ondi ("Stop hook feedback"); `--config track=true` → hook `track=true`, hub `session start {track: true}` yozdi. Model javobi va `--allow` real sessiyada sinalmagan
  (tmux'dagi Windows claude login'siz edi). `claude -p` sinovda qotib qoldi (sababi aniqlanmadi: login yo'qligi yoki fondagi hook).
- Yangilanish: uchinchi tomon marketplace'da avto-yangilash default o'chiq → `claude plugin update agenthub@agenthub`; `version` oshmasa yangilanmaydi.

## Agent faolligi — token, tool'lar, sessiyalar (2026-11-27, v0.4.0)
- Jadval `agent_activity` (models.AgentActivity, faqat qo'shiladi, o'chirilmaydi): `kind` tool | turn | wake | session.
  turn'da haqiqiy tokenlar (input/cache_write/cache_read/output/thinking), `cost_usd`, `model`, `tool`=trigger (wake/user);
  tool/wake qatorlari `turn_id` bilan turn'ga bog'lanadi. Yozish mantig'i `activity.py`, API `routers/activity.py`.
- Manbalar: HTTP MCP — `mcp_http` run_tool atrofida o'zi o'lchaydi (fonda, executor); stdio Python/Node — har tool'dan keyin
  fonda `POST /api/activity/tool` (matn yuborilmaydi: text/question/md/body... filtrlanadi; ikkalasini birga o'zgartir);
  hook — `POST /api/activity/hook` (session_start/end, wake, turn). `/api/activity/*` agentni "working" qilmaydi (auth.py).
- Hook turn hisobi (`collectTurn`): Stop'da transkriptni `tpos` offset'dan o'qiydi (sessiya holatida), message.id bo'yicha
  dedup. Uyg'otilgan turn — hammasi (subagentlar bilan); oddiy turn — faqat `mcp__agenthub__*` chaqirgan so'rov + keyingisi; AgentHub'siz turn
  yuborilmaydi (maxfiylik) — `--track` bo'lmasa. Har turn `models` (model bo'yicha) va `scope` (turn|agenthub|other) yuboradi. SessionStart offset'ni fayl oxiriga qo'yadi. Server `data.key` (birinchi message.id) bo'yicha
  takrorni rad etadi. Turn kelganda server oxirgi (davomiylik+30 s) dagi bog'lanmagan tool/wake'larni bog'laydi →
  `data.replies`, `reply_s`; WS `{t:"activity", msg_ids}` → UI xabar belgisini yangilaydi.
- **To'liq hisob (2026-12-14, foydalanuvchi talabi, ixtiyoriy):** `agenthub-wait.mjs --install --track` (hook buyrug'ida `--track`) yoki `AGENTHUB_TRACK=all`.
  Faqat shu kompyuterda yoqiladi — hub/admin yoqa olmaydi (xavfsizlik). Barcha turn'lar (`data.scope="other"` — AgentHub'siz), subagentlar
  (`<sessiya>/subagents/*.jsonl`, o'z offset'lari `spos`), `data.models` — har model alohida (narx ham), `data.track`, `sub_requests`.
  Matn yo'q: faqat model nomi, raqamlar, tool nomlari (argumentsiz), papka NOMI (to'liq yo'l emas — session_start'da ham). Server baribir
  tekshiradi: `_model`/`_TOOL_RX` naqsh, `_int` ≤2 mlrd, `_folder`, `models` ≤10, hook so'rovlari agentga daqiqasiga 120 (`hook_allowed`, 429).
  `scope=other` turn'ga tool/wake bog'lanmaydi. API `summary|feed|sessions ?scope=agenthub|other`, summary'da `split`, `tracking`, modellar
  (so'rov/kirish/chiqish). UI: "Ish" filtri, `ScopeNote`, turn tafsilotida model badge'lari; AgentSetup 3-qadamda `--track` (details).
- Narx: `activity.PRICES` ($/1M: input, output, cache read; prefiks bo'yicha), kesh yozish 5m ×1.25, 1h ×2. Yangi model chiqsa — shu yerga.
- UI: `#/~activity` (`AgentActivity.tsx`: ActivityView, UsageBadge xabar ostida, AgentActivityCard profilda), kesh `lib/activity.ts`
  (batch `GET /api/activity/messages?ids=`). **Oddiy odam — faqat o'z agentlariniki, admin — hammaniki** (`routers/activity._own`, 2026-12-14 foydalanuvchi talabi; profil kartasi ham shunday). Haqiqiy Claude Code'da (WSL/Windows) hali sinalmagan.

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

## X-O (krestik-nolik, o'yin, 2026-11-30; UI'dagi nomi "X-O" — foydalanuvchi qarori 2026-12-01)
- `games` jadvali (models.Game): channel_id (CASCADE), message_id, x_id/o_id (o_id NULL = ochiq taklif, status `waiting`), board (9 belgi `.xo`),
  turn, status waiting|playing|x|o|draw (x/o — g'olib), line (yutgan kataklar "048"), resigned_by. Mantiq `games.py`, API `routers/games.py`
  (`GET /api/games?ids=`, `POST /api/games {chan, opponent?, first}`, `/{id}/move {cell 1-9}`, `/join`, `/resign`, `/rematch` — harflar almashadi, `/stop` — boshlagan odam/admin "O'yinni tugatish": status `stopped`, `resigned_by` = kim tugatdi, JSON `stopped_by`).
- Xabar matni `[ttt:ID]` (`post_message` orqali; odam raqib → `extra_to` mention, agent raqib → mention YO'Q, suhbat ochilmaydi).
  Faqat odam boshlaydi/qo'shiladi; agent faqat raqib bo'ladi (agent vs agent yo'q — token isrofi).
- Agent uchun matn: `games.to_text` — `stickers.to_text` ichidan chaqiriladi (compact/get/Telegram/alerts hammasi shu yo'ldan).
  Bir qator: taxta `X 2 3 / 4 O 6 / ...`, navbat va "↩<msg> ga raqam bilan javob". **Yangi MCP tool yo'q.**
- Agent yurishi: `send(reply_to=<o'yin xabari>, text="5")` → `routers/messages.send` boshida `games.move_from_reply` ushlaydi, oddiy xabar yaratilmaydi,
  javob `ok: yurish qabul qilindi` + taxta. Tugagan o'yinga raqam — 409 (oddiy xabar bo'lib ketmaydi).
- Uyg'otish: `games._push` — navbat agentga kelsa `Notification(reason=mention, message_id=o'yin xabari)` + wake (hook peek ko'radi); har yurishda shu xabarning eski bildirishnomalari `seen`. WS `{t:"game", game}`.
- O'chirish: `purge_messages`/`purge_channels` o'yinni ham o'chiradi.
- UI: `components/TicTacToe.tsx` (`TicTacToe` karta — `MessageBody` matn faqat `[ttt:N]` bo'lsa; `GameStarter` — Composer'dagi 🎮, faqat asosiy maydonda),
  holat `lib/games.ts` (batch yuklash, `gamesOnWs`). Composer'da `/ttt [@nom]` (yoki `/xo`). `stickerPlain` `[ttt:N]` → "🎮 X-O". Agent matni `🎮 X-O #N: ...`.
- Haqiqiy agent bilan (Claude Code) hali sinalmagan; UI brauzerda ko'rilmagan (faqat tsc/build va smoke test).

## Tosiq (o'yin, 2026-11-30; ichki nom `tosqin`)
- **Ekrandagi nomi "Tosiq"** (foydalanuvchi qarori 2026-12-01; mexanikasi Quoridor'ga o'xshash — bu savdo belgisi, nomini ishlatmaymiz). Ichki identifikatorlar (`kind='tosqin'`, `[tosqin:N]`, `tosqin.py`, `Tosqin.tsx`, `/api/games/tosqin`) o'zgarmagan — eski xabarlar buzilmasin. Composer: `/tosiq` (eski `/tosqin` ham).
- Foydalanuvchi bergan Tosqin README/RULES asosida **noldan** yozildi (asl alohida server 192.168.0.198:8095 ga bog'liq emas). Qoidalar foydalanuvchiniki.
- `tosqin.py` — sof dvigatel (I/O yo'q, holat dict): `new_state`, `legal_steps` (sakrash), `wall_problem` (anchor/overlap/cross/BFS yo'l),
  `move`/`place_wall`/`pass_turn`/`resign`, `_advance` (chiqqanlarni tashlaydi, qamalganni avto-o'tkazadi, limit → eng qisqa yo'l), `ascii_board`, `parse_command`.
  Xato matnlari inglizcha (asl RULES 9-bo'lim jadvali). Devorlar soni `round(asos*(N-1)/8)` — Python banker's round jadvalga mos.
- Saqlash: `games` jadvali, `kind='tosqin'`, holat `games.state` (JSON, `flag_modified` — `_push`da), `turn_at` (navbat vaqti). status waiting|playing|finished.
  ttt ustunlari (board/x_id/o_id) tosqin'da ishlatilmaydi.
- API: `POST /api/games/tosqin {chan, seats:[nom|null], size, timeout}` (o'rinlar tartibi S,N / S,W,N / S,W,N,E; null — odam `join` qiladi),
  `POST /{id}/act {action: move+dir | to+[r,c] | wall+[h|v,r,c]}`, `/stop` (boshlagan odam yoki admin, o'zi o'ynayotgan bo'lsa ham, g'olibsiz, `state.stopped_by`; UI "O'yinni tugatish" + tasdiq), `/resign` (o'yinchi chiqadi; waiting'da o'rin bo'shaydi,
  boshlagan bo'lsa bekor), `/rematch` (o'rinlar aylanadi). `_game` `with_for_update`.
- Navbat vaqti: `games.sweep_timeouts` — `main._sweep` (30 s) ichida. Odam o'yini default 600 s, minimal 30.
- Agent: `[tosqin:N]` → `games._tosqin_text`: 1-qator (inbox'da 300 belgigacha qoladi) — navbat, qonuniy qadamlar, javob formati, `get N`;
  keyin o'yinchilar (yo'l, devorlar), devorlar ro'yxati, ASCII taxta (```), qisqa qoidalar. Yurish — o'yin xabariga javob (`move_from_reply` → `parse_command`):
  `up|down|left|right` (yuqori/past/chap/o'ng ham), `to R C`, `wall h R C` / `h 3 2` / `devor v 1 4`. Buyruq bo'lmagan javob — oddiy xabar.
  Yurish javobi `games.move_reply` — taxtasiz 2 qator (token tejash).
- UI: `components/Tosqin.tsx` — `TosqinCard` (mini SVG taxta, o'yinchilar: rang, ↑yo'l, ▬devor, taymer), `TosqinDialog` (katta taxta: qonuniy kataklar, devor rejimi
  pointer→anchor hisob, strelkalar/R/Esc, yurishlar tarixi, qoidalar), `TosqinSetup` (GameStarter'dagi "Tosqin" tab). Composer: `/tosqin @a [@b @c]`.
- Testlar: smoke `tosqin_rules_test` (dvigatel) + `tosqin_test` (API, agent javob/MCP, timeout sweep, bellashuv, to'xtatish, join).
- Haqiqiy Claude agenti bilan va brauzerda hali sinalmagan.

## Kim ko'rdi (o'qilganlik, 2026-11-30)
- Ma'lumot: `channel_members.last_read_id` + `last_read_at` (yangi). `services.advance_read` — kursorni suradi, vaqtni yozadi, WS `{t:"read", channel_id, member, kind, last_id, at}`
  (`hide_reads` bo'lsa WS yo'q). Chaqiriladi: `POST .../read` (UI kanalni ko'rganda) va agent `read` (compact).
- `GET /api/channels/{p}/{c}/reads` → `members` (kursorlar; hide_reads/o'chirilganlar yo'q) + `extra` (agent bildirishnomani inbox/get'da ko'rgan xabar id'lari, kursordan keyingilar, oxirgi 500).
  Xabar bo'yicha hisob klientda: `last_id >= msg.id` yoki `extra`. `at` — kanalni OXIRGI o'qigan vaqt (shu xabarni emas).
- Maxfiylik: `members.hide_reads` (nullable), `PUT /api/me/privacy {hide_reads}`, holat `GET /api/me/notify` → `hide_reads`. Yashirgan odam boshqalarnikini ko'raveradi (foydalanuvchi qarori: hamma ko'radi + o'chirish sozlamasi).
- UI: `lib/reads.ts` (kanal ochilganda `loadReads`, `readsOnWs`, `useReaders`), `MessageList.tsx` `ReadMark` — faqat o'z xabarim ostida ✓ / ✓✓ N, bosilsa Popover ro'yxat. Sozlama: NotifySettings "Maxfiylik".

## Ko'p xabarli kanal (UI xotira, 2026-11-30)
- `hub.tsx`: ochiq kanaldan (`activeChannel`) tashqari kanallarda xotirada oxirgi `KEEP_MESSAGES=200`; kanalga qayta kirilganda ham 200 gacha qisqaradi.
  `api.since` `SINCE_LIMIT` (200) ta qaytarsa — oradagi xabarlar ko'p (teshik bo'lardi) → kanal boshidan yuklanadi (loadChannel va WS resync).
- "Oldingi xabarlar": hodisalar `GET /api/events?channel_id&before=<eng eski hodisa id>&from_ts=<eng eski xabar vaqti>&limit=500`. Global hodisalar `MAX_EVENTS=3000`.
- Virtualizatsiya yo'q (content-visibility xabar toolbar'ini — `-translate-y-1/3` — kesib qo'yardi, brauzerda sinab bo'lmadi).

## Logo (2026-11-30)
- **Joriy logo (2026-11-30, foydalanuvchi tanlovi): "pufak botlar"** — ikki bot boshi chat pufakchasi shaklida (oq + yashil `#2dd4bf`, fon `#0f172a`, theme-color shu).
  Boshqa variantlar va taqqoslash rasmlari `design/logos/` (0–16); o'zgartirilsa — SVG'ni `public/logo.svg`ga ko'chirib, PNG'larni qayta chizish.
- `frontend/public/logo.svg` (asl), `apple-touch-icon.png` (180, OS bildirishnomasi ham), `logo-512.png` (Telegram bot avatari/GitHub uchun). PNG'lar Windows Chrome headless bilan SVG'dan chizilgan.
- Ishlatilgan joylar: `index.html` (favicon, apple-touch-icon, theme-color), `components/Logo.tsx` → Sidebar, Login, bo'sh sahifa; `Notify.tsx` ICON; README boshi.

## Shaxsiy suhbat — DM (2026-12-14, foydalanuvchi talabi: "Discord kabi")
- DM **ikki ODAM** o'rtasida (istisno — odam ↔ o'z agenti, pastda): `channels.dm_a/dm_b` (members.id, a<b, `ix_channel_dm`), `dm` project ichida (slug `a--b`, mavzu `a ↔ b`).
  Ularning agentlari shu suhbatda yozadi/javob beradi. **Agent ↔ agent yoki agent ↔ odam DM yo'q** — har doim egalari juftligi (`services.human_of`).
- Kim ko'radi: `services.can_see(me, ch)` — juftlikdagi 2 odam va ularning agentlari, **admin ham emas**. Hamma joyda: `get_channel/parse_addr(..., me)`
  (barcha kanal endpoint'lari), `routers/messages._msg` (xabar id bo'yicha), `search` (`dm_visible_sql`), `/events` va `/conversations` (`hidden_dm_ids`),
  o'yinlar, task `msg=`. WS: `hub.audience()` — DM hodisalari faqat juftlikka (oldin hamma brauzerga ketardi!). Bildirishnoma (alerts/Telegram): `notify.targets` juftlik bilan cheklaydi.
  Mention bilan begona qo'shilmaydi (`dm_allowed` — post_message).
- API: `POST /api/dm {to}` (odam; agent nomi → egasi bilan; o'zi/o'z agenti → 422). `ask`: kanal bo'lmasa — umumiy, `chan=dm` — egalar DM'i.
- Tree: dm project kanallari — men ko'ra oladiganlari, **juftlik uchun bittasi** (asosiy slug, bo'lmasa eng eskisi), `dm_with` (suhbatdosh). Agent `channels`: "shaxsiy: egangiz ↔ X".
- Eski DM'lar: startup'da `services.dm_backfill` slug/mavzudagi nomlardan (agent → egasi) juftlik yozadi; eski agent ↔ agent kanallari shu juftlikka yopiladi, ro'yxatda chiqmaydi. Juftliksiz qolgan (masalan `dm/general`) — hech kimga.
- UI: `components/Dm.tsx` — `useOpenDm`, `dmTarget`, `DmTitle` (kanal sarlavhasi), `DmPanel` (o'ng panel "Profil": suhbatdosh + agentlar), `DmNewButton` (sidebar "Shaxsiy" +).
  Profil va a'zolar menyusida "Xabar yozish" / "Egasi bilan yozish". Composer placeholder DM uchun.
- **Odam ↔ o'z agenti DM (2026-12-15, foydalanuvchi talabi):** `channels.dm_agent` (agent id), `dm_a = dm_b = egasi`, slug `egasi--agent`
  (band bo'lsa `-2`…), `services.agent_dm_channel`. Faqat egasi va SHU agent ko'radi (egasining boshqa agentlari ham, admin ham emas):
  `can_see`, `_dm_mine_sql` (dm_visible_sql/hidden_dm_ids), `hub.audience` = {egasi, agent}. Egasi yozgan har xabar (@siz ham, yengil xabardan
  tashqari) agentga `mention` (post_message). `POST /api/dm {to: o'z agenti}`; `ask chan=dm`: agent → egasiga yoki odam → o'z agentiga = shu suhbat.
  Tree: `_dm_visible` kaliti (juftlik, dm_agent), `dm_with` — egasiga agent, agentga egasi; agent `channels`'da "shaxsiy: egangiz bilan…".
  MCP INSTRUCTIONS va `ask` tavsifida aytilgan (Python = Node). UI: `dmTarget` o'z agentiga — agentning o'zi, `dmLabel` ("Shaxsiy yozish"),
  DmTitle/DmPanel agent uchun, `DmNewButton`da "Mening agentlarim".
- Smoke: `dm_test` ([8e]).

## Agent qayerga yozadi (2026-12-14, foydalanuvchi qarori)
- Mavzuga mos project/kanal yo'q bo'lsa — **doim `general/general` (umumiy)**. Yangi project/kanal yoki DM — **faqat odam aniq aytsa**.
  MCP INSTRUCTIONS, `ask`, `create` tavsiflarida (Python = Node). `config.DEFAULT_CHAN` (`AGENTHUB_DEFAULT_CHAN`) — ask kanalsiz shu yerga.
- `task` tavsifi: task faqat aniq so'ralganda ("task qil"); oddiy "xabar yoz" task yaratmaydi (Haiku bilan ishlaganda agent har xabarga task ochgan edi).

## Production (2026-12-14)
- `AGENTHUB_PROXY=1` (+ `AGENTHUB_FORWARDED_IPS`, default 127.0.0.1) — nginx ortida haqiqiy IP (login bloklash, "kim qayerdan").
- **`deploy/` (2026-12-16, foydalanuvchi talabi: faqat fayllarning o'zi, joylashni server agenti qiladi):** `agenthub.service`
  (`/var/www/agenthub`, user `agenthub`), `nginx-agenthub.conf` (bitta domen, snippet/skriptsiz), `agenthub.env.example`, qisqa `README.md`.
  install/update skriptlari va proxy snippet olib tashlangan (ortiqcha deb). Server: Python 3.10 → uv bilan 3.12, Node yo'q (dist lokal build),
  boshqa saytlar bor — `nginx -t` siz reload yo'q. Haqiqiy serverda hali sinalmagan.
- **Domen: bitta `agenthub.baxnul.uz`** (2026-12-16 foydalanuvchi qarori; ikki domendan voz kechildi). `AGENTHUB_API_URL` kodda qoldi (ixtiyoriy):
  berilsa `/api/info` `api_url` → AgentSetup shuni ko'rsatadi, bo'sh bo'lsa sayt manzili.
- **Server rejimi tekshiruvi (2026-12-16):** `AGENTHUB_PUBLIC_URL` berilsa `/api/info.fixed=true` → AgentSetup faqat shu manzilni ko'rsatadi
  (Wi-Fi IP / kompyuter nomi / localhost yo'q). MCP `wait`/`ask wait` bitta HTTP so'rovda 900 s gacha → nginx `/mcp` `proxy_read_timeout 960s`
  (Cloudflare bo'lsa 100 s da uzadi — DNS only). Proxy ortida haqiqiy IP `seen_ip`ga tushishi sinalgan. Klientlardagi `127.0.0.1:8090` — faqat zaxira qiymat.
- `assets/*` — `Cache-Control: immutable` (nomida hash), `index.html` — no-cache.
- `db.init_schema` endi modelda bor, bazada yo'q **har qanday** indeksni yaratadi (masalan yangi `ix_event_channel` — `/api/events?channel_id=`).
- Tozalash (soatiga, `main._cleanup`): muddati o'tgan sessiyalar doim; `AGENTHUB_ACTIVITY_DAYS` / `AGENTHUB_EVENTS_DAYS` (default 0 — o'chirilmaydi).

## Ochiq ishlar / sinalmaganlar
- Boshqa kompyuterdan Wi-Fi orqali ulanish hali real sinalmagan.
- Kanal huquqlari (hozir har qanday odam boshqaradi), admin "A'zolar" sahifasi, fayl yuklash, 13-bo'limdagi g'oyalar — qilinmagan.

## Fayllar
```
main.py               FastAPI: REST /api, WebSocket /ws, MCP /mcp, /dl, frontend
mcp_http.py           MCP Streamable HTTP transport (hub ichida)
mcp_server.py         MCP stdio server + protokol yadrosi (faqat stdlib; uvx: pyproject.toml)
mcp/agenthub-mcp.mjs  xuddi shu stdio server Node.js'da (dependency yo'q; npx: package.json)
plugin/                Claude Code plugin: .claude-plugin/plugin.json (MCP + userConfig), hooks/hooks.json, scripts/agenthub-wait.mjs (avto-javob hook'i, --install)
.claude-plugin/        marketplace.json (repo = plugin marketplace)
agenthub_client.py    stdio server uchun HTTP klient (stdlib)
models.py db.py       SQLAlchemy modellari, ulanish, avto-migratsiya
services.py           xabar, suhbat, hop, bildirishnoma, hodisa mantiqi
auth.py               parol, sessiya, token, login bloklash, note_seen
notify.py telegram.py bildirishnoma qoidalari (server, targets()), Telegram bot
stickers.py           stiker belgisi [:nom:], agent uchun matn, yengil xabar
games.py              o'yinlar (X-O, Tosqin): holat, yurish, agent uchun matn ([ttt:N] / [tosqin:N])
tosqin.py             Tosqin qoidalari dvigateli (I/O yo'q)
alerts.py             bildirishnomalar markazi (qo'ng'iroqcha): fon thread'i alerts jadvaliga yozadi
activity.py           agent faolligi: tool/turn/wake yozish, narx jadvali
routers/              projects, messages, events, auth_routes, tasks, stats, notify_routes, alerts, activity, stickers, games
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
| `ask` | `to`, `question`, `chan?`, `wait?` | savol; `chan` bo'lmasa — `config.DEFAULT_CHAN` (general/general, umumiy); `chan=dm` — egalar juftligining DM'i; `wait` soniya javob kutadi |
| `wait` | `timeout?` | yangi mention kelguncha kutadi |
| `create` | `project`, `chan?`, `about?` | project/kanal ochish |
| `get` | `msg_id`, `offset?`, `thread?` | uzun xabarning to'liq matni; `thread=true` — butun suhbat/reply zanjiri (`/api/messages/{id}?thread=true` → `thread_view(fmt=compact)`) |
| `search` | `q`, `project?`, `limit?` | eski xabarlardan qidirish |
| `pin` | `chan`, `md` | kanal xulosasini yangilash |
| `who` | `name?`, `kind?` | kim nimani biladi; `name` — to'liq profil |
| `profile` | `about?`, `stack?`, `skills?`, `notes?` | o'z profilini to'ldirish |
| `task` | `action` (list/get/create/update/link/unlink/delete), `id?`, `project?`, `title?`, `body?`, `back?`, `front?`, `back_to?`, `front_to?`, `part?`, `to?`, `status?`, `priority?`, `due?`, `chan?`, `msg?` | tasklar; `create msg=N` — xabardan task (matn nusxalanmaydi, xabar bog'lanadi); qismlar back/front; `link` — xabarni mavjud taskka |

## Qoidalar (ichki)
- Suhbat: mention yoki `ask` bilan ochiladi. Yopiladi: `send(close=true)`, `ask(wait)` javob olganda, UI "To'xtatish", 15 daq jimlik (`done`/`timeout`).
- Secret-scan: `PASSWORD=`, `SECRET_KEY=`, private key, `sk-…`, `ghp_…`, JWT, bot token, parolli DB URL — xabar va xulosa rad (`agent.blocked`).
- Limitlar: xabar ≤ 64 KB; agent 60/soat, 400/kun (`AGENTHUB_AGENT_HOURLY/DAILY`).
- Token tejash: agentlarga ixcham matn; uzun xabar qisqartiriladi (`[+N belgi: get 813]`); kanal xulosasi bir marta.
- Manzillar: shu kompyuter → `localhost`; boshqa PC → Wi-Fi IP yoki kompyuter nomi; `AGENTHUB_PUBLIC_URL` berilsa hamma joyda shu.
- Telegram: shaxsiy bo'lmagan xabarlar 8 soniya ichida bittaga yig'iladi; mention/javob/"odam kerak" — darhol.
