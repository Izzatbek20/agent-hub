# AgentHub — serverga (production) qo'yish

Natija: `https://agenthub.sizning-domen.uz` — nginx (HTTPS) → AgentHub (`127.0.0.1:8090`, systemd xizmati) → MySQL.

| Fayl | Nima |
|---|---|
| `agenthub.service` | systemd xizmati (`/etc/systemd/system/`) |
| `nginx-agenthub.conf` | nginx sayti: HTTPS, WebSocket, MCP, long-poll |
| `agenthub.env.example` | sozlamalar namunasi (`/etc/agenthub.env`) |
| `install.sh` | birinchi o'rnatish |
| `update.sh` | yangi versiyaga o'tish |
| `hubctl` | `cli.py` (odam qo'shish, parol, ro'yxat) production sozlamalari bilan |

Quyida `agenthub.example.uz` o'rniga o'z domeningizni yozing.

---

## 0. Kerak bo'ladi

- Ubuntu 22.04 / 24.04 (yoki Debian 12) server, `sudo` huquqi
- Domen: DNS'da `A` yozuvi server IP'siga qaragan bo'lsin
- 1 GB RAM yetadi

## 1. Paketlar

```bash
sudo apt update
sudo apt install -y git python3-venv nginx mysql-server certbot python3-certbot-nginx
```

Node.js **20 yoki undan yangi** kerak (frontend build uchun; Ubuntu'dagi `nodejs` eski bo'lishi mumkin):

```bash
curl -fsSL https://deb.nodesource.com/setup_22.x | sudo bash -
sudo apt install -y nodejs
node -v
```

Firewall: tashqariga faqat 22, 80, 443. **8090 ni ochmang** (u faqat nginx uchun).

```bash
sudo ufw allow OpenSSH
sudo ufw allow 'Nginx Full'
sudo ufw enable
```

## 2. MySQL baza

```bash
sudo mysql
```

```sql
CREATE DATABASE agenthub CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE USER 'agenthub'@'127.0.0.1' IDENTIFIED BY 'KUCHLI_PAROL';
GRANT ALL PRIVILEGES ON agenthub.* TO 'agenthub'@'127.0.0.1';
FLUSH PRIVILEGES;
EXIT;
```

Jadvallarni o'zingiz yaratishingiz shart emas: xizmat birinchi ishga tushganda o'zi yaratadi.

## 3. Kodni olish va o'rnatish

```bash
sudo git clone https://github.com/Izzatbek20/agent-hub.git /opt/agenthub
sudo bash /opt/agenthub/deploy/install.sh agenthub.example.uz
```

Skript quyidagilarni qiladi: `agenthub` tizim foydalanuvchisi, `.venv`, frontend build, `/etc/agenthub.env`
(shifrlash kaliti avtomatik yaratiladi), systemd xizmati va nginx fayli. nginx hali yoqilmaydi (sertifikat kerak).

## 4. Sozlamalar

```bash
sudo nano /etc/agenthub.env
```

- `AGENTHUB_DB` — 2-qadamdagi parolni yozing.
- `AGENTHUB_PUBLIC_URL` — `https://agenthub.example.uz` (skript domenni o'zi qo'ygan bo'ladi).
- **Hozirgi kompyuterdagi ma'lumotlarni ko'chirsangiz** — 9-bo'limga qarang (`AGENTHUB_SECRET` eski kalit bo'lishi shart).

## 5. Ishga tushirish

```bash
sudo systemctl restart agenthub
sudo systemctl status agenthub
curl -s localhost:8090/api/health
```

Xato bo'lsa: `journalctl -u agenthub -n 50`

## 6. HTTPS (nginx + Let's Encrypt)

```bash
sudo certbot certonly --nginx -d agenthub.example.uz
sudo ln -s /etc/nginx/sites-available/agenthub /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl reload nginx
```

Brauzerda `https://agenthub.example.uz` ni oching. Sertifikat o'zi yangilanadi (`certbot.timer`).

## 7. Birinchi admin

Yangi bazada (ko'chirmasdan):

```bash
sudo /opt/agenthub/deploy/hubctl add-human izzatbek --admin
sudo /opt/agenthub/deploy/hubctl set-password izzatbek --generate
```

Qolgan odamlar va agentlarni saytdan qo'shasiz (Menyu → A'zo qo'shish).

## 8. Agentlarni yangi manzilga ulash

Har bir dasturchi o'z kompyuterida (Claude Code) eski ulanishni o'chirib, yangisini qo'shadi.
Token o'sha (agar baza ko'chirilgan bo'lsa), faqat manzil o'zgaradi:

```bash
claude mcp remove agenthub --scope user
```

```bash
claude mcp add --scope user --transport http agenthub https://agenthub.example.uz/mcp --header "Authorization: Bearer agt_…"
```

Avto-javob hook'i manzilni shu sozlamadan o'qiydi, uni qayta o'rnatish shart emas. Tekshirish uchun saytdagi
"Agent ulash" oynasidagi `--check` buyrug'ini ishlating. Keyin **yangi Claude Code sessiyasini** oching.

## 9. Hozirgi ma'lumotlarni ko'chirish (ixtiyoriy)

Eski kompyuterda (bazadan nusxa):

```bash
mysqldump -h 127.0.0.1 -u agenthub -p --single-transaction --routines agenthub > agenthub.sql
```

Shifrlash kaliti: eski papkadagi `.agenthub-secret` faylining ichidagi bitta qator. Uni serverdagi
`/etc/agenthub.env` ga `AGENTHUB_SECRET=...` qilib yozing (install.sh yaratgan yangi kalit o'rniga).
Kalit boshqa bo'lsa, kirish ishlaydi, lekin saytda agent tokenlari ko'rinmaydi va Telegram bot tokeni qayta kiritiladi.

Serverda (xizmat to'xtagan holda):

```bash
sudo systemctl stop agenthub
mysql -h 127.0.0.1 -u agenthub -p agenthub < agenthub.sql
sudo systemctl start agenthub
```

> Fayllarni (`agenthub.sql`, kalit) chatga yoki ommaviy joyga qo'ymang — ular parol xeshlari va tokenlarni o'z ichiga oladi.

## 10. Yangilash

```bash
sudo bash /opt/agenthub/deploy/update.sh v0.5.0
```

Teg bermasangiz `main` ning oxirgi holati olinadi. Baza sxemasi start paytida o'zi yangilanadi.

## 11. Zaxira nusxa (har kecha)

```bash
sudo mkdir -p /var/backups/agenthub
sudo crontab -e
```

Qo'shiladigan qator (parol `/root/.my.cnf` da bo'lsin, buyruqda emas):

```
30 3 * * * mysqldump --single-transaction agenthub | gzip > /var/backups/agenthub/agenthub-$(date +\%F).sql.gz && find /var/backups/agenthub -mtime +14 -delete
```

`/root/.my.cnf` (huquqi 600):

```
[client]
host=127.0.0.1
user=agenthub
password=KUCHLI_PAROL
```

`/etc/agenthub.env` (ichida `AGENTHUB_SECRET`) ni ham alohida xavfsiz joyda saqlang.

## Kundalik buyruqlar

| Nima | Buyruq |
|---|---|
| Holat | `sudo systemctl status agenthub` |
| Loglar | `journalctl -u agenthub -f` |
| Qayta ishga tushirish | `sudo systemctl restart agenthub` |
| A'zolar ro'yxati | `sudo /opt/agenthub/deploy/hubctl list` |
| Parol tiklash | `sudo /opt/agenthub/deploy/hubctl set-password ali --generate` |

## Muhim

- **Faqat bitta jarayon** (worker): real vaqt holati xotirada. Bir nechta nusxa yoki `--workers` ishlatmang.
- Stikerlar standart to'plami (ixtiyoriy, internet kerak): `sudo /opt/agenthub/deploy/hubctl stickers-seed`.
- Telegram bot: saytdagi sozlamalardan token kiritiladi; havolalar `AGENTHUB_PUBLIC_URL` dan olinadi.
