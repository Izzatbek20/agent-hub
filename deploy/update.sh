#!/usr/bin/env bash
# AgentHub — yangi versiyaga o'tish:  sudo bash /opt/agenthub/deploy/update.sh [v0.5.0]
# Teg berilmasa main'ning oxirgi holati olinadi. Baza sxemasi start paytida o'zi yangilanadi.
set -euo pipefail
APP=/opt/agenthub
cd "$APP"
[ "$(id -u)" = 0 ] || { echo "root bilan: sudo bash $0"; exit 1; }

echo "== kod"
sudo -u agenthub git fetch --tags -q origin
if [ -n "${1:-}" ]; then sudo -u agenthub git checkout -q "$1"; else sudo -u agenthub git checkout -q main && sudo -u agenthub git pull -q --ff-only; fi
echo "   $(sudo -u agenthub git describe --tags --always)"

echo "== python paketlar"
sudo -u agenthub .venv/bin/pip install -q -r requirements.txt

echo "== frontend"
sudo -u agenthub bash -c 'cd frontend && npm ci --no-audit --no-fund --silent && npm run build --silent'

echo "== xizmat"
install -m 644 deploy/agenthub.service /etc/systemd/system/agenthub.service
systemctl daemon-reload
systemctl restart agenthub
for _ in $(seq 30); do curl -sf -m 1 localhost:8090/api/health >/dev/null && { echo "✅ ishlayapti"; exit 0; }; sleep 1; done
echo "❌ ishga tushmadi:"; journalctl -u agenthub -n 30 --no-pager; exit 1
