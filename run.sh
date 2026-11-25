#!/usr/bin/env bash
# AgentHub boshqaruvi:  ./run.sh start | stop | restart | status | logs
cd "$(dirname "$0")" || exit 1
PY=.venv/bin/python
PORT=$(grep -E '^AGENTHUB_PORT=' .env 2>/dev/null | cut -d= -f2); PORT=${PORT:-8090}

pid() { ss -ltnp 2>/dev/null | grep ":$PORT " | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2; }

status() {
  local p; p=$(pid)
  if [ -n "$p" ]; then
    echo "✅ ishlayapti (PID $p)"
    echo "   shu kompyuter: http://localhost:$PORT"
    for ip in $(hostname -I); do case $ip in 192.168.*|10.*|172.1[6-9].*|172.2?.*|172.3[01].*) echo "   Wi-Fi/LAN:     http://$ip:$PORT";; esac; done
  else
    echo "⛔ ishlamayapti"
  fi
}

start() {
  if [ -n "$(pid)" ]; then echo "allaqachon ishlayapti"; status; return; fi
  echo "ishga tushirilmoqda…"
  setsid nohup $PY main.py >> agenthub.log 2>&1 < /dev/null &
  for _ in $(seq 30); do curl -s -m 1 "localhost:$PORT/api/health" >/dev/null && { status; return; }; sleep 0.5; done
  echo "❌ ishga tushmadi. Oxirgi log:"; tail -15 agenthub.log; return 1
}

stop() {
  local p; p=$(pid)
  if [ -z "$p" ]; then echo "ishlamayapti"; return; fi
  kill "$p"; for _ in $(seq 20); do [ -z "$(pid)" ] && { echo "⛔ to'xtatildi"; return; }; sleep 0.3; done
  kill -9 "$p" 2>/dev/null; echo "⛔ majburan to'xtatildi"
}

case "$1" in
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  status) status ;;
  logs) tail -f agenthub.log ;;
  *) echo "Ishlatish: ./run.sh start | stop | restart | status | logs" ;;
esac
