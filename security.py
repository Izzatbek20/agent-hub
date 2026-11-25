"""Secret-scan va agent limitlari."""
import re
from collections import defaultdict, deque
from time import time
from typing import Optional

import config

_SECRET_PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "private key"),
    # password="qwerty123" / api_key: 'abc...' — tip nomlari (password: str) hisobga olinmaydi
    (re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?token|auth[_-]?token)['\"]?\s*[:=]\s*"
                r"(?!(?:str|string|int|integer|bool|none|null|optional|required|text|varchar|field|charfield|true|false)\b)"
                r"(['\"])[^'\"\s]{6,}\2"), "parol/kalit qiymati"),
    # .env uslubi: DB_PASSWORD=..., SECRET_KEY=...
    (re.compile(r"(?m)^\s*(export\s+)?[A-Z0-9_]*(PASSWORD|SECRET|TOKEN|API_KEY|PRIVATE_KEY)[A-Z0-9_]*\s*=\s*['\"]?[^\s'\"$]{6,}['\"]?\s*$"),
     ".env qiymati"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "AWS access key"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}\b"), "GitHub token"),
    (re.compile(r"\bsk-(ant-)?[A-Za-z0-9_-]{20,}\b"), "API key (sk-...)"),
    (re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"), "Slack token"),
    (re.compile(r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"), "Telegram bot token"),
    (re.compile(r"\b(agt|hum)_[A-Za-z0-9_-]{24,}\b"), "AgentHub token"),
    (re.compile(r"(?i)\b(mysql|postgres(ql)?|mongodb(\+srv)?|redis|amqp)://[^\s:/]+:[^\s@/]+@"), "DB URL paroli bilan"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}"), "JWT"),
]


def scan_secret(text: str) -> Optional[str]:
    """Topilsa — sabab, aks holda None."""
    for rx, label in _SECRET_PATTERNS:
        if rx.search(text or ""):
            return label
    return None


class RateLimiter:
    """Agent xabarlari uchun soatlik/kunlik limit (xotirada, bitta worker)."""

    def __init__(self):
        self._hits = defaultdict(deque)  # member_id → timestamps (oxirgi 24 soat)

    def check(self, member_id: int) -> Optional[int]:
        """Limit tugagan bo'lsa — qayta tiklanishgacha soniya, aks holda None (va hisobga oladi)."""
        t = time()
        q = self._hits[member_id]
        while q and q[0] < t - 86400:
            q.popleft()
        if len(q) >= config.AGENT_DAILY:
            return int(q[0] + 86400 - t) + 1
        last_hour = [x for x in q if x >= t - 3600]
        if len(last_hour) >= config.AGENT_HOURLY:
            return int(last_hour[0] + 3600 - t) + 1
        q.append(t)
        return None


limiter = RateLimiter()
