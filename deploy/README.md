# Serverga qo'yish

| Fayl | Joyi |
|---|---|
| `agenthub.service` | `/etc/systemd/system/agenthub.service` |
| `nginx-agenthub.conf` | `/etc/nginx/sites-available/agenthub` |
| `agenthub.env.example` | `/etc/agenthub.env` (parol va kalitni yozing) |

Domen bitta: `agenthub.baxnul.uz` — sayt ham, agentlar (`/mcp`) ham shu yerda.
Sertifikat: `certbot certonly --nginx -d agenthub.baxnul.uz`.

Eslatmalar:
- Python 3.11+ (`uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements.txt`).
- `frontend/dist` git'da bor (serverda Node shart emas).
- MySQL: alohida `agenthub` baza, foydalanuvchiga faqat `agenthub.*` huquqi. Jadvallarni xizmat o'zi yaratadi.
- Faqat bitta jarayon. 8090 tashqariga ochilmaydi.
- nginx'ni `nginx -t` dan keyin reload qiling.
- `/mcp` uchun `proxy_read_timeout 960s` kerak (agentning `wait` tool'i 15 daqiqagacha kutadi). Domen Cloudflare orqali bo'lsa,
  u 100 soniyada uzadi — `agenthub` yozuvini "DNS only" (kulrang bulut) qiling.
- Birinchi admin: `.venv/bin/python cli.py add-human <login> --admin` (env bilan: `set -a; . /etc/agenthub.env; set +a`).
