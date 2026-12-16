#!/usr/bin/env bash
# AgentHub — serverga birinchi o'rnatish (Ubuntu/Debian). Root bilan ishga tushiring:
#   sudo git clone https://github.com/Izzatbek20/agent-hub.git /opt/agenthub
#   sudo bash /opt/agenthub/deploy/install.sh agenthub.example.uz
# Qayta ishga tushirsa bo'ladi: bor narsani buzmaydi (env va nginx fayllari ustiga yozilmaydi).
set -euo pipefail

APP=/opt/agenthub
USER_=agenthub
DOMAIN=${1:-}
cd "$APP"

[ "$(id -u)" = 0 ] || { echo "root bilan ishga tushiring: sudo bash $0 <domen>"; exit 1; }
for c in python3 node npm nginx; do
  command -v "$c" >/dev/null || { echo "❌ '$c' topilmadi. O'rnating: apt install python3-venv nodejs npm nginx"; exit 1; }
done

echo "== 1. Tizim foydalanuvchisi: $USER_"
id "$USER_" >/dev/null 2>&1 || useradd --system --home-dir "$APP" --shell /usr/sbin/nologin "$USER_"

echo "== 2. Python muhiti (.venv)"
[ -x .venv/bin/python ] || python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "== 3. Frontend build (frontend/dist)"
(cd frontend && npm ci --no-audit --no-fund && npm run build)

echo "== 4. Sozlamalar: /etc/agenthub.env"
if [ ! -f /etc/agenthub.env ]; then
  install -m 640 -o root -g "$USER_" deploy/agenthub.env.example /etc/agenthub.env
  KEY=$(.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())")
  sed -i "s|^AGENTHUB_SECRET=.*|AGENTHUB_SECRET=$KEY|" /etc/agenthub.env
  [ -n "$DOMAIN" ] && sed -i "s|https://agenthub.example.uz|https://$DOMAIN|" /etc/agenthub.env
  NEED_EDIT=1
else
  echo "   bor — o'zgartirilmadi"
fi

chown -R "$USER_:$USER_" "$APP"

echo "== 5. systemd xizmati"
install -m 644 deploy/agenthub.service /etc/systemd/system/agenthub.service
systemctl daemon-reload
systemctl enable agenthub >/dev/null

echo "== 6. nginx"
if [ -n "$DOMAIN" ] && [ ! -f /etc/nginx/sites-available/agenthub ]; then
  sed "s/agenthub.example.uz/$DOMAIN/g" deploy/nginx-agenthub.conf > /etc/nginx/sites-available/agenthub
  echo "   /etc/nginx/sites-available/agenthub yozildi (hali yoqilmagan — sertifikatdan keyin, qo'llanmaga qarang)"
else
  echo "   o'tkazib yuborildi (domen berilmagan yoki fayl bor)"
fi

echo
if [ "${NEED_EDIT:-}" = 1 ]; then
  echo "⚠️  Endi /etc/agenthub.env da AGENTHUB_DB parolini yozing, keyin:"
else
  echo "Tayyor. Ishga tushirish:"
fi
echo "   sudo systemctl restart agenthub && sudo systemctl status agenthub"
echo "   curl -s localhost:8090/api/health"
