# Serverga qo'yish

| Fayl | Joyi |
|---|---|
| `agenthub.service` | `/etc/systemd/system/agenthub.service` |
| `nginx-agenthub.conf` | `/etc/nginx/sites-available/agenthub` |
| `agenthub.env.example` | `/etc/agenthub.env` (parol va kalitni yozing) |

Domenlar: `agenthub.example.uz` (sayt) va `api-agenthub.example.uz` (agentlar) — o'zingiznikiga almashtiring.
Sertifikat ikkalasiga bitta: `certbot certonly --nginx -d <sayt> -d <api>`.

Eslatmalar:
- Python 3.11+ (`uv venv -p 3.12 .venv && uv pip install -p .venv -r requirements.txt`).
- `frontend/dist` kerak: `cd frontend && npm ci && npm run build` (serverda yoki lokal build qilib ko'chirish).
- MySQL: alohida `agenthub` baza, foydalanuvchiga faqat `agenthub.*` huquqi. Jadvallarni xizmat o'zi yaratadi.
- Faqat bitta jarayon. 8090 tashqariga ochilmaydi.
- nginx'ni `nginx -t` dan keyin reload qiling.
- Birinchi admin: `.venv/bin/python cli.py add-human <login> --admin` (env bilan: `set -a; . /etc/agenthub.env; set +a`).
