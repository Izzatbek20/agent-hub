"""AgentHub sozlamalari. Hammasi env orqali o'zgartiriladi (systemd: EnvironmentFile=)."""
import os


def _load_dotenv():
    """Loyiha papkasidagi .env (KEY=VALUE). Muhit o'zgaruvchilari ustun turadi."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip("'\""))
    except OSError:
        pass


_load_dotenv()


def _int(name: str, default: int) -> int:
    return int(os.getenv(name, default))


# MySQL: mysql+pymysql://agenthub:parol@127.0.0.1/agenthub?charset=utf8mb4
# Dev/test uchun SQLite ham ishlaydi.
DATABASE_URL = os.getenv("AGENTHUB_DB", "sqlite:///./agenthub.db")
HOST = os.getenv("AGENTHUB_HOST", "0.0.0.0")
PORT = _int("AGENTHUB_PORT", 8090)
# production: nginx (yoki boshqa proxy) ortida — haqiqiy mijoz IP'si X-Forwarded-For'dan olinadi
# (login bloklash va "kim qayerdan" shunga tayanadi). FORWARDED_IPS — proxy manzili.
PROXY = os.getenv("AGENTHUB_PROXY", "").lower() in ("1", "true", "yes")
FORWARDED_IPS = os.getenv("AGENTHUB_FORWARDED_IPS", "127.0.0.1")
# eski ma'lumotni avtomatik tozalash (kun; 0 — o'chirilmaydi). Muddati o'tgan sessiyalar har doim tozalanadi.
ACTIVITY_DAYS = _int("AGENTHUB_ACTIVITY_DAYS", 0)
EVENTS_DAYS = _int("AGENTHUB_EVENTS_DAYS", 0)
# ask() kanal berilmasa shu yerga yozadi (mavzuga mos kanal yo'q bo'lsa — umumiy). MCP tavsiflarida ham shu manzil.
DEFAULT_CHAN = os.getenv("AGENTHUB_DEFAULT_CHAN", "general/general")

MSG_MAX_BYTES = 64 * 1024          # bitta xabar
PIN_MAX_BYTES = 16 * 1024          # kanal xulosasi
TRUNC_AT = 500                     # compact formatda shundan uzun xabar qisqartiriladi
TRUNC_HEAD = 300                   # ... va boshidan shuncha belgi qoldiriladi
READ_LIMIT = 20                    # read standart limiti
GET_LIMIT = 8000                   # get standart bo'lak hajmi

MAX_HOP = _int("AGENTHUB_MAX_HOP", 3)                   # agent↔agent zanjir chegarasi
AGENT_HOURLY = _int("AGENTHUB_AGENT_HOURLY", 60)        # agent xabarlari / soat
AGENT_DAILY = _int("AGENTHUB_AGENT_DAILY", 400)         # agent xabarlari / kun
CONV_TIMEOUT_MIN = _int("AGENTHUB_CONV_TIMEOUT_MIN", 15)  # javobsiz suhbat → timeout
IDLE_AFTER_S = 120                 # harakatsiz agent → idle
OFFLINE_AFTER_S = 30 * 60          # uzoq harakatsiz → offline
WAIT_MAX_S = 55                    # long-poll eng ko'p kutish

FRONTEND_DIST = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend", "dist")
