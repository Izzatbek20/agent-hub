#!/usr/bin/env bash
# AgentHub — serverga birinchi o'rnatish (Ubuntu/Debian). Root bilan, kod turgan papkadan qat'i nazar:
#   sudo bash /var/www/agenthub/deploy/install.sh agenthub.domen.uz api-agenthub.domen.uz
#   (1-domen — sayt, 2-domen — agentlar uchun API)
# Kod qayerda bo'lsa (/opt/agenthub, /var/www/agenthub, ...) — o'sha yerda o'rnatadi.
# Python: uv bilan (tizim Python'iga tegmaydi), versiya AGENTHUB_PYTHON (default 3.12).
# Frontend: Node 20+ bo'lsa build qiladi; bo'lmasa oldindan build qilingan frontend/dist ishlatiladi.
# Qayta ishga tushirsa bo'ladi: env va nginx fayllari ustiga yozilmaydi.
set -euo pipefail

APP=$(cd "$(dirname "$0")/.." && pwd)
USER_=agenthub
PYVER=${AGENTHUB_PYTHON:-3.12}
DOMAIN=${1:-}
API_DOMAIN=${2:-}
[ -n "$DOMAIN" ] && [ -z "$API_DOMAIN" ] && { echo "Ikki domen kerak: sudo bash $0 <sayt-domen> <api-domen>"; exit 1; }
cd "$APP"

[ "$(id -u)" = 0 ] || { echo "root bilan ishga tushiring: sudo bash $0 <domen>"; exit 1; }
UV=${UV:-$(command -v uv || true)}
[ -z "$UV" ] && for p in /root/.local/bin/uv /usr/local/bin/uv /root/.cargo/bin/uv; do [ -x "$p" ] && UV=$p && break; done
[ -x "${UV:-}" ] || { echo "❌ uv topilmadi. Yo'lini bering: sudo UV=/to'liq/yo'l/uv bash $0 $DOMAIN"; exit 1; }
command -v nginx >/dev/null || echo "⚠️  nginx topilmadi — 6-qadam o'tkazib yuboriladi"
echo "Papka: $APP   uv: $UV   Python: $PYVER"

echo "== 1. Tizim foydalanuvchisi: $USER_"
id "$USER_" >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin "$USER_"

echo "== 2. Python $PYVER (.venv, uv)"
# Python loyiha ichiga o'rnatiladi (.python/) — root'ning uy papkasida emas, aks holda xizmat uni o'qiy olmaydi
export UV_PYTHON_INSTALL_DIR="$APP/.python"
if ! .venv/bin/python -c "import sys; assert sys.version_info >= (3, 11)" 2>/dev/null; then
  rm -rf .venv
  "$UV" venv -q -p "$PYVER" --python-preference only-managed .venv
fi
"$UV" pip install -q -p .venv/bin/python -r requirements.txt
.venv/bin/python -c "import fastapi, pydantic, sqlalchemy, pymysql; print('   python', __import__('sys').version.split()[0], '— paketlar joyida')"

echo "== 3. Frontend (frontend/dist)"
if command -v node >/dev/null && node -e 'process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)'; then
  (cd frontend && npm ci --no-audit --no-fund && npm run build)
elif [ -f frontend/dist/index.html ]; then
  echo "   Node 20+ yo'q — oldindan build qilingan frontend/dist ishlatiladi"
else
  echo "❌ frontend/dist yo'q va Node 20+ yo'q. O'z kompyuteringizda:"
  echo "     cd frontend && npm ci && npm run build"
  echo "     rsync -a --delete frontend/dist/ <server>:$APP/frontend/dist/"
  echo "   keyin bu skriptni qayta ishga tushiring."
  exit 1
fi

echo "== 4. Sozlamalar: /etc/agenthub.env"
if [ ! -f /etc/agenthub.env ]; then
  install -m 640 -o root -g "$USER_" deploy/agenthub.env.example /etc/agenthub.env
  KEY=$(.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
  sed -i "s|^AGENTHUB_SECRET=.*|AGENTHUB_SECRET=$KEY|" /etc/agenthub.env
  if [ -n "$DOMAIN" ]; then
    sed -i "s|https://api-agenthub.example.uz|https://$API_DOMAIN|; s|https://agenthub.example.uz|https://$DOMAIN|" /etc/agenthub.env
  fi
  NEED_EDIT=1
else
  echo "   bor — o'zgartirilmadi"
fi
grep -q '^AGENTHUB_HOST=127.0.0.1' /etc/agenthub.env || echo "⚠️  /etc/agenthub.env da AGENTHUB_HOST=127.0.0.1 emas — 8090 tashqariga ochiq bo'lishi mumkin!"

chown -R "$USER_:$USER_" "$APP"

echo "== 5. systemd xizmati"
sed "s|/opt/agenthub|$APP|g" deploy/agenthub.service > /etc/systemd/system/agenthub.service
chmod 644 /etc/systemd/system/agenthub.service
systemctl daemon-reload
systemctl enable agenthub >/dev/null

echo "== 6. nginx"
if command -v nginx >/dev/null && [ -n "$DOMAIN" ] && [ ! -f /etc/nginx/sites-available/agenthub ]; then
  install -m 644 deploy/nginx-agenthub-proxy.conf /etc/nginx/snippets/agenthub-proxy.conf
  sed "s/api-agenthub.example.uz/$API_DOMAIN/g; s/agenthub.example.uz/$DOMAIN/g" deploy/nginx-agenthub.conf > /etc/nginx/sites-available/agenthub
  echo "   /etc/nginx/sites-available/agenthub yozildi — HALI YOQILMAGAN (sertifikatdan keyin, qo'llanma 6-bo'lim)"
else
  echo "   o'tkazib yuborildi (nginx/domen yo'q yoki fayl bor)"
fi

echo
[ "${NEED_EDIT:-}" = 1 ] && echo "⚠️  Endi /etc/agenthub.env da AGENTHUB_DB parolini yozing. Keyin:" || echo "Tayyor. Ishga tushirish:"
echo "   sudo systemctl restart agenthub && sudo systemctl status agenthub --no-pager"
echo "   curl -s localhost:8090/api/health"
