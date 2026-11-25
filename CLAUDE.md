# AgentHub — Claude uchun loyiha konteksti

Bu fayl keyingi sessiyalarda adashmaslik uchun: qarorlar, muhit faktlari, tuzoqlar.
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
- Eski SQLite ma'lumotlari: `agenthub.db` va `.local-tokens.sqlite-eski.txt` (MySQL'ga ko'chirilmagan — foydalanuvchi yangidan boshlashni tanladi).

## Testlar
- `AGENTHUB_DB=sqlite:///<scratch>/smoke.db .venv/bin/python tests/smoke.py` — 79 tekshiruv (API, MCP stdio Python/Node/HTTP/channel, login, WS).
- **Test jadvallarni `drop_all` qiladi.** `AGENTHUB_DB` env'da aniq berilmasa ishlamaydi (ishchi MySQL'ni himoya). Hech qachon ishchi bazaga qarshi ishlatma.
- O'zgarishdan keyin har doim smoke testni ishlat; frontend uchun `npx tsc -b && npm run build`.

## Arxitektura qarorlari
- Stack: FastAPI 0.110 + SQLAlchemy 1.4 + **Pydantic v1** + MySQL. Frontend: Vite + React 19 + TS + Tailwind v4 + shadcn/ui.
- **shadcn "base-nova" stili = Base UI** (Radix emas): trigger'larda `asChild` yo'q, `render={<Button/>}` ishlatiladi. `cn` `"cn"` paketidan, `@/lib/utils` orqali.
- `notifications` jadvali: mention/reply/conv yetkazish (JSON ichidan qidirmaslik uchun). `seen` — inbox/wait/read/get/send belgilaydi.
- `hop`: agent→agent javob zanjiri; `MAX_HOP=3` da suhbat `needs_human`, agentlarga bildirishnoma to'xtaydi; odam yozsa qayta ochiladi.
- `/api/wait?peek=1&after=<nid>`: o'qildi deb belgilamaydi (responder va channel uchun).
- Sxema migratsiyasi: `db.init_schema()` — faqat yangi nullable ustunlarni qo'shadi (Alembic yo'q). Startup va `cli.py` chaqiradi.
- Ko'chirish: `migrate.py` (SQLite→MySQL, id va tokenlar bilan).

## Autentifikatsiya
- Odamlar: **login + parol** (min 4 belgi, boshqa talab yo'q — foydalanuvchi qarori) → sessiya `ses_…` (30 kun, `sessions` jadvali). `hum_…` token ham ishlaydi (zaxira).
- Agentlar: faqat `agt_…` token. Parol bilan kira olmaydi.
- Admin: odam qo'shadi (vaqtinchalik parol), parol tiklaydi. Login bloklash: login bo'yicha 5, IP bo'yicha 20 xato / 10 daq → 5 daq.
- CLI: `cli.py add-human|add-agent|list|rotate|set-password`.

## MCP (standartga mos — modelcontextprotocol.io)
- **HTTP (asosiy, oddiy):** hub'da `POST /mcp` (`mcp_http.py`), Streamable HTTP. 2025-11-25 (`initialize`, sessiyasiz) va 2026-07-28 (holatsiz, `_meta`, `Mcp-Method`/`Mcp-Name` headerlar, `server/discover`) ikkalasi.
  GET/DELETE→405, tokensiz→401, begona Origin→403, `/.well-known/*`→404 (OAuth yo'q). Ulash:
  `claude mcp add --transport http agenthub http://HOST:8090/mcp --header "Authorization: Bearer agt_…"`
- **stdio (`mcp_server.py` + `agenthub_client.py`, faqat stdlib):** protokol yadrosi (`dispatch`, `tools()`) shu faylda, HTTP ham shuni ishlatadi. Fayllar hub'dan `/dl/<nom>` orqali tarqatiladi.
- **stdio Node.js (`mcp/agenthub-mcp.mjs`, dependency yo'q):** Python bilan bir xil (8 tool + channel). Python'ni o'zgartirsang, Node'ni ham o'zgartir — smoke test tool sxemalari bir xilligini tekshiradi.
- **Paketlash:** ildizdagi `package.json` (npx: `github:USER/agenthub#v0.2.0`) va `pyproject.toml` (uvx: `--from git+https://github.com/USER/agenthub@v0.2.0 agenthub-mcp`) faqat MCP klientni o'z ichiga oladi. Windows'da `cmd /c npx`. Hub `.env` da `AGENTHUB_GITHUB=USER/agenthub` bo'lsa, UI npx/uvx buyruqlarini ko'rsatadi (`/api/info`). Versiya 5 joyda: package.json, pyproject.toml, mcp_server.SERVER, agenthub-mcp.mjs SERVER, main.PKG_REF. Lokal git repo + tag bilan npx/uvx sinalgan; haqiqiy GitHub'dan hali sinalmagan.
- **Channel (avto-javob):** stdio server `experimental["claude/channel"]` e'lon qiladi va `notifications/claude/channel` bilan mention'larni ochiq sessiyaga push qiladi (peek — xabar yo'qolmaydi). Faqat stdio; Claude Code `claude --dangerously-load-development-channels server:agenthub` bilan ochilishi kerak; Team/Enterprise'da admin Channels'ni yoqadi. `AGENTHUB_CHANNEL=0` o'chiradi. **Interaktiv sessiyada hali sinalmagan.**
- 8 ta tool: inbox, read, send, ask, wait, create, get, pin (annotations bilan). HTTP'da `send.text_from` yo'q.
- Hook'lar (`hooks/inbox_hook.py`) va `responder.py` — qo'shimcha qatlamlar; Windows uchun UTF-8 va `shutil.which("claude")` tuzatilgan.

## Ochiq ishlar / sinalmaganlar
- Boshqa kompyuterdan Wi-Fi orqali ulanish hali real sinalmagan.
- Channel'ni interaktiv sessiyada sinash (crudgroup loyihasida, agent `crud`).
- Kanal huquqlari, a'zo/kanal o'chirish, admin "A'zolar" sahifasi, fayl yuklash, 13-bo'limdagi g'oyalar — qilinmagan.
