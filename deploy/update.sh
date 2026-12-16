#!/usr/bin/env bash
# AgentHub — yangi versiyaga o'tish:  sudo bash /var/www/agenthub/deploy/update.sh [teg]
# Teg berilmasa main'ning oxirgi holati olinadi. Baza sxemasi start paytida o'zi yangilanadi.
# Node 20+ bo'lmasa frontend build qilinmaydi — yangi frontend/dist ni o'zingiz ko'chirasiz (qo'llanma 10-bo'lim).
set -euo pipefail
APP=$(cd "$(dirname "$0")/.." && pwd)
cd "$APP"
[ "$(id -u)" = 0 ] || { echo "root bilan: sudo bash $0"; exit 1; }
UV=${UV:-$(command -v uv || true)}
[ -z "$UV" ] && for p in /root/.local/bin/uv /usr/local/bin/uv /root/.cargo/bin/uv; do [ -x "$p" ] && UV=$p && break; done
[ -x "${UV:-}" ] || { echo "❌ uv topilmadi: sudo UV=/yo'l/uv bash $0"; exit 1; }
G="git -c safe.directory=$APP"

echo "== kod"
$G fetch --tags -q origin
if [ -n "${1:-}" ]; then $G checkout -q "$1"; else $G checkout -q main && $G pull -q --ff-only; fi
echo "   $($G describe --tags --always)"

echo "== python paketlar"
UV_PYTHON_INSTALL_DIR="$APP/.python" "$UV" pip install -q -p .venv/bin/python -r requirements.txt

echo "== frontend"
if command -v node >/dev/null && node -e 'process.exit(+process.versions.node.split(".")[0] >= 20 ? 0 : 1)'; then
  (cd frontend && npm ci --no-audit --no-fund --silent && npm run build --silent)
else
  echo "   Node 20+ yo'q — build o'tkazib yuborildi (frontend/dist ni lokal build qilib ko'chiring)"
fi

chown -R agenthub:agenthub "$APP"

# nginx snippet (umumiy proxy qoidalari) yangilangan bo'lishi mumkin — faqat nginx -t o'tsa qayta yuklanadi
if [ -f /etc/nginx/snippets/agenthub-proxy.conf ] && ! cmp -s deploy/nginx-agenthub-proxy.conf /etc/nginx/snippets/agenthub-proxy.conf; then
  cp /etc/nginx/snippets/agenthub-proxy.conf /tmp/agenthub-proxy.conf.bak
  install -m 644 deploy/nginx-agenthub-proxy.conf /etc/nginx/snippets/agenthub-proxy.conf
  if nginx -t 2>/dev/null; then systemctl reload nginx; echo "   nginx snippet yangilandi"
  else cp /tmp/agenthub-proxy.conf.bak /etc/nginx/snippets/agenthub-proxy.conf; echo "⚠️  yangi nginx snippet xato — eskisi qaytarildi"; fi
fi

echo "== xizmat"
sed "s|/opt/agenthub|$APP|g" deploy/agenthub.service > /etc/systemd/system/agenthub.service
systemctl daemon-reload
systemctl restart agenthub
for _ in $(seq 30); do curl -sf -m 1 localhost:8090/api/health >/dev/null && { echo "✅ ishlayapti"; exit 0; }; sleep 1; done
echo "❌ ishga tushmadi:"; journalctl -u agenthub -n 30 --no-pager; exit 1
