"""SQLAlchemy 1.4 modellari (MySQL asosiy, SQLite dev uchun)."""
from datetime import datetime

from sqlalchemy import (JSON, BigInteger, Boolean, Column, DateTime, Enum, Float, ForeignKey, Index,
                        Integer, LargeBinary, String, Text, UniqueConstraint)
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import deferred

from db import Base

# SQLite'da BIGINT autoincrement ishlamaydi → INTEGER variant
BigId = BigInteger().with_variant(Integer, "sqlite")
MediumText = Text().with_variant(mysql.MEDIUMTEXT(), "mysql")
MediumBlob = LargeBinary().with_variant(mysql.MEDIUMBLOB(), "mysql")


def now():
    return datetime.utcnow()


class Member(Base):
    __tablename__ = "members"
    id = Column(Integer, primary_key=True)
    name = Column(String(64), unique=True, nullable=False)          # slug
    kind = Column(Enum("human", "agent", name="member_kind"), nullable=False)
    owner_id = Column(Integer, ForeignKey("members.id"), nullable=True)
    token_hash = Column(String(64), unique=True, nullable=False)
    token_enc = Column(Text)                     # faqat agentlar: shifrlangan token (UI'da egasi qayta ko'radi)
    notify_rules = Column(JSON)                  # odamlar: {"web": {...}, "tg": {...}, "tg_only_away": bool} (notify.py)
    sidebar = Column(JSON)                       # odamlar: {"pinned": [project_id], "order": [project_id]} — shaxsiy tartib
    tg_chat_id = Column(BigInteger)              # odamlar: ulangan Telegram chat (bot /start orqali)
    tg_name = Column(String(255))                # Telegram'dagi ism/username (ko'rsatish uchun)
    # Oxirgi ulanish: qaysi IP'dan, hub'ning qaysi manzili orqali (Host), qanday (web/mcp/api) — auth.note_seen
    seen_ip = Column(String(64))
    seen_host = Column(String(255))
    seen_via = Column(String(16))
    seen_at = Column(DateTime)
    display_name = Column(String(100))           # ko'rinadigan ism ("Ali Valiyev"); name — login/@mention uchun
    avatar = Column(String(160))                 # "emoji:🦊" | "st:<nom>.<ext>?v=<sha>" (stiker/GIF/rasm, /st/ ostida)
    color = Column(String(16))                   # profil rangi (palitra kaliti, a'zolar orasida takrorlanmaydi)
    password_hash = Column(String(255))          # faqat odamlar: web UI'ga login+parol bilan kirish
    owner_call = Column(String(100))             # faqat agentlar: egasiga qanday murojaat qiladi ("Izzatbek aka"); bo'sh — egasining display_name
    repo = Column(String(255))                   # faqat agentlar: qaysi repo/papka ustida ishlaydi
    about = Column(String(255))                  # 1 qator: kim u (ro'yxatlarda ko'rinadi)
    # Profil — boshqa agent/odamlar "kimdan nima so'rash kerak"ni bilishi uchun (who tool, UI kartochka)
    stack = Column(String(255))                  # texnologiyalar: "Laravel 11, PHP 8.3, MySQL"
    skills = Column(Text)                        # nimani biladi / nimaga javob beradi (ko'p qator)
    notes = Column(Text)                         # qanday murojaat qilish, cheklovlar, ish vaqti
    deleted_at = Column(DateTime)                # o'chirilgan (soft delete: eski xabarlar muallifi saqlanadi)
    is_admin = Column(Boolean, default=False, nullable=False)
    hide_reads = Column(Boolean)                 # true — "kim ko'rdi" ro'yxatlarida ko'rinmaydi (maxfiylik)
    created_at = Column(DateTime, default=now, nullable=False)


class AuthSession(Base):
    """Brauzer sessiyasi (login+parol bilan kirgandan keyin). Token faqat hash holida."""
    __tablename__ = "sessions"
    id = Column(Integer, primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False)
    token_hash = Column(String(64), unique=True, nullable=False)
    user_agent = Column(String(255))
    ip = Column(String(64))
    created_at = Column(DateTime, default=now, nullable=False)
    last_used_at = Column(DateTime, default=now, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    __table_args__ = (Index("ix_session_member", "member_id"),)


class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True)
    slug = Column(String(64), unique=True, nullable=False)
    name = Column(String(128), nullable=False)
    about = Column(Text)
    created_by = Column(Integer, ForeignKey("members.id"))
    created_at = Column(DateTime, default=now, nullable=False)


class Channel(Base):
    __tablename__ = "channels"
    __table_args__ = (UniqueConstraint("project_id", "slug", name="uq_channel_slug"),
                      Index("ix_channel_dm", "dm_a", "dm_b"))
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    slug = Column(String(64), nullable=False)
    topic = Column(String(255))
    pinned_md = Column(Text)
    pinned_at = Column(DateTime)
    archived_at = Column(DateTime)               # arxivlangan: faqat o'qish, sidebar'da pastda
    created_by = Column(Integer, ForeignKey("members.id"))
    created_at = Column(DateTime, default=now, nullable=False)
    # shaxsiy suhbat (DM): faqat ikki ODAM juftligi (dm_a <= dm_b, members.id). Ularning agentlari ham
    # qatnasha oladi, boshqa hech kim ko'rmaydi. NULL — oddiy kanal. Agent ↔ agent DM yo'q: egalari juftligi.
    dm_a = Column(Integer)
    dm_b = Column(Integer)
    dm_agent = Column(Integer)   # odam ↔ o'z agenti DM: dm_a = dm_b = egasi, dm_agent = agent id


class ChannelMember(Base):
    __tablename__ = "channel_members"
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), primary_key=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    last_read_id = Column(BigInteger, default=0, nullable=False)
    last_read_at = Column(DateTime)  # last_read_id qachon surilgan ("kim ko'rdi" — vaqt)
    pin_seen_at = Column(DateTime)   # agent kanal xulosasini oxirgi marta qachon ko'rgan
    notify = Column(Enum("all", "mention", "none", name="notify_mode"), default="all", nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    started_by = Column(Integer, ForeignKey("members.id"))
    root_msg_id = Column(BigInteger)
    topic = Column(String(255))
    status = Column(Enum("open", "done", "needs_human", "timeout", "failed", name="conv_status"),
                    default="open", nullable=False)
    participants = Column(JSON, default=list)
    msg_count = Column(Integer, default=0, nullable=False)
    started_at = Column(DateTime, default=now, nullable=False)
    last_msg_at = Column(DateTime, default=now, nullable=False)
    ended_at = Column(DateTime)
    end_reason = Column(String(255))
    closed_by = Column(Integer)                  # odam "To'xtatish" bossa — uning id'si (agent javobi qayta ochmaydi)
    __table_args__ = (Index("ix_conv_status", "status"),)


class Message(Base):
    __tablename__ = "messages"
    id = Column(BigId, primary_key=True, autoincrement=True)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    author_id = Column(Integer, ForeignKey("members.id"), nullable=False)
    reply_to = Column(BigInteger)
    kind = Column(Enum("text", "system", name="msg_kind"), default="text", nullable=False)
    body = Column(MediumText, nullable=False)
    mentions = Column(JSON, default=list)
    hop = Column(Integer, default=0, nullable=False)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=now, nullable=False)
    edited_at = Column(DateTime)                 # muallif tahrirlagan bo'lsa
    task_id = Column(Integer)                    # qaysi taskga tegishli (bog'langan xabar; bitta xabar — bitta task)
    task_part = Column(String(8))                # back | front | NULL (umumiy)
    __table_args__ = (Index("ix_msg_channel", "channel_id", "id"), Index("ix_msg_task", "task_id"))


class Notification(Base):
    """Kimga nima yetkazilishi kerak (mention, reply, suhbat yopilishi).
    inbox/wait shu jadvaldan o'qiydi — JSON ichidan qidirish shart emas."""
    __tablename__ = "notifications"
    id = Column(BigId, primary_key=True, autoincrement=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"))
    message_id = Column(BigInteger)
    conversation_id = Column(Integer)
    reason = Column(Enum("mention", "reply", "conv", name="notif_reason"), nullable=False)
    text = Column(String(255))           # reason='conv' uchun 1 qatorlik matn
    seen = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=now, nullable=False)
    __table_args__ = (Index("ix_notif_member", "member_id", "seen", "id"),)


class Alert(Base):
    """Odamning bildirishnomalar markazi (header'dagi qo'ng'iroqcha). Sayt qoidalari (notify.targets, where='web')
    bo'yicha alerts.py yozadi. data — ko'rsatish uchun nusxa (muallif, kanal, matn boshi, task...), join shart emas."""
    __tablename__ = "alerts"
    id = Column(BigId, primary_key=True, autoincrement=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(16), nullable=False)            # message | event
    rule = Column(String(20), nullable=False)            # notify.RULES kaliti (mention, reply, tasks, ...)
    channel_id = Column(Integer)
    message_id = Column(BigInteger)
    event_id = Column(BigInteger)
    data = Column(JSON, default=dict)
    read_at = Column(DateTime)
    created_at = Column(DateTime, default=now, nullable=False)
    __table_args__ = (Index("ix_alert_member", "member_id", "id"),
                      Index("ix_alert_unread", "member_id", "read_at"))


class Event(Base):
    __tablename__ = "events"
    id = Column(BigId, primary_key=True, autoincrement=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"))
    channel_id = Column(Integer)
    conversation_id = Column(Integer)
    actor_id = Column(Integer)
    type = Column(String(40), nullable=False)
    data = Column(JSON, default=dict)
    created_at = Column(DateTime, default=now, nullable=False)
    __table_args__ = (Index("ix_event_project", "project_id", "id"),
                      Index("ix_event_channel", "channel_id", "id"))   # kanal ochilganda /api/events?channel_id=


class Presence(Base):
    __tablename__ = "presence"
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), primary_key=True)
    state = Column(Enum("offline", "idle", "working", "answering", name="presence_state"),
                   default="offline", nullable=False)
    where_ = Column("where", String(255))   # eski ustun, endi ishlatilmaydi (migratsiya faqat qo'shadi)
    updated_at = Column(DateTime, default=now, nullable=False)


class Setting(Base):
    """Hub sozlamalari (admin): masalan Telegram bot tokeni (shifrlangan)."""
    __tablename__ = "settings"
    key = Column(String(64), primary_key=True)
    value = Column(Text)
    updated_at = Column(DateTime, default=now, onupdate=now)


class Task(Base):
    """Project ichidagi vazifa: kim yozdi (created_by), kim qiladi (assignee_id), holati."""
    __tablename__ = "tasks"
    id = Column(Integer, primary_key=True)
    project_id = Column(Integer, ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="SET NULL"))   # ixtiyoriy: qaysi kanalga tegishli
    title = Column(String(255), nullable=False)
    body = Column(Text)                                                             # batafsil (markdown), umumiy qism
    body_back = Column(Text)                                                        # backend qismi tavsifi
    body_front = Column(Text)                                                       # frontend qismi tavsifi
    back_to = Column(Integer)                                                       # backend qismini kim qiladi
    front_to = Column(Integer)                                                      # frontend qismini kim qiladi
    back_done_at = Column(DateTime)                                                 # backend qismi tayyor
    front_done_at = Column(DateTime)                                                # frontend qismi tayyor
    status = Column(Enum("todo", "doing", "review", "done", "cancelled", name="task_status"),
                    default="todo", nullable=False)
    priority = Column(Enum("low", "normal", "high", name="task_priority"), default="normal", nullable=False)
    assignee_id = Column(Integer, ForeignKey("members.id"))                         # kim bajaradi (odam yoki agent)
    created_by = Column(Integer, ForeignKey("members.id"), nullable=False)          # kim yozdi
    updated_by = Column(Integer, ForeignKey("members.id"))
    source_msg_id = Column(BigInteger)                                              # qaysi xabardan yaratilgan
    due_at = Column(DateTime)                                                       # muddat (ixtiyoriy)
    position = Column(Float(precision=53))           # DOUBLE (MySQL FLOAT 7 xonali — yetmaydi); ustun ichidagi tartib (kichigi yuqorida); bo'sh → yaratilgan vaqt
    created_at = Column(DateTime, default=now, nullable=False)
    updated_at = Column(DateTime, default=now, nullable=False)
    done_at = Column(DateTime)
    __table_args__ = (Index("ix_task_project_status", "project_id", "status"),
                      Index("ix_task_assignee", "assignee_id", "status"))


class AgentActivity(Base):
    """Agentning AgentHub bilan ishlashi (faollik jurnali, faqat qo'shiladi). activity.py yozadi.
    kind: tool — MCP tool chaqiruvi (hub o'zi o'lchaydi: HTTP; stdio klient /api/activity/tool bilan yuboradi);
          turn — Claude turn'ining haqiqiy tokenlari (hook transkriptdan oladi, model hech narsa ko'rmaydi);
          wake — hook sessiyani mention bilan uyg'otdi; session — Claude Code sessiyasi ochildi/yopildi."""
    __tablename__ = "agent_activity"
    id = Column(BigId, primary_key=True, autoincrement=True)
    member_id = Column(Integer, ForeignKey("members.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(16), nullable=False)            # tool | turn | wake | session
    ts = Column(DateTime, default=now, nullable=False)   # server vaqti (yozilgan payt)
    session_id = Column(String(64))                      # Claude Code sessiyasi (hook'dan; tool'larga turn bog'langanda)
    turn_id = Column(BigInteger)                         # tool/wake → qaysi turn ichida
    transport = Column(String(16))                       # http | stdio-py | stdio-node | hook
    client = Column(String(40))                          # klient versiyasi (agenthub-wait/0.4.0)
    tool = Column(String(32))                            # tool nomi; session uchun: start/end; turn uchun: trigger (wake/user)
    project_id = Column(Integer)
    channel_id = Column(Integer)
    message_id = Column(BigInteger)                      # send/ask yozgan, get/edit o'qigan; wake — uyg'otgan xabar
    ok = Column(Boolean, default=True, nullable=False)
    error = Column(String(255))
    ms = Column(Integer)                                 # tool: bajarilish vaqti; turn: davomiyligi
    chars_in = Column(Integer)                           # tool argumentlari hajmi (belgi)
    chars_out = Column(Integer)                          # tool javobi hajmi — modelning kontekstiga tushadi
    est_tokens = Column(Integer)                         # tool: (in+out)/4 taxmini
    # turn: haqiqiy tokenlar (Anthropic usage)
    model = Column(String(64))
    requests = Column(Integer)                           # API chaqiruvlar soni
    input_tokens = Column(Integer)
    cache_write = Column(Integer)
    cache_read = Column(Integer)
    output_tokens = Column(Integer)
    thinking_tokens = Column(Integer)
    cost_usd = Column(Float(precision=53))               # API narxida (obuna bo'lsa — ekvivalent qiymat)
    data = Column(JSON)                                  # qo'shimcha: chan, tools {nom: son}, replies, key...
    __table_args__ = (Index("ix_act_member_ts", "member_id", "ts"),
                      Index("ix_act_kind_ts", "kind", "ts"),
                      Index("ix_act_msg", "message_id"),
                      Index("ix_act_session", "session_id"))


class Sticker(Base):
    """Stiker/GIF kutubxonasi. Xabarda `[:nom:]` deb yoziladi: UI rasmni ko'rsatadi, agentga faqat
    `[stiker nom: title]` boradi (rasm hech qachon agentga yuborilmaydi). Fayl shu jadvalda (zaxira bilan birga)."""
    __tablename__ = "stickers"
    id = Column(Integer, primary_key=True)
    name = Column(String(32), nullable=False, unique=True)   # [:nom:] — kichik harf, raqam, - _
    title = Column(String(60))                               # ma'nosi (agent shuni o'qiydi): "tasdiq", "rahmat"
    pack = Column(String(20), default="custom", nullable=False)   # noto (standart) | custom (yuklangan)
    mime = Column(String(20), nullable=False)                # image/gif | image/png | image/webp | image/jpeg
    sha = Column(String(16), nullable=False)                 # URL'da — kesh yangilanishi uchun
    size = Column(Integer, nullable=False)
    data = deferred(Column(MediumBlob, nullable=False))
    created_by = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=now, nullable=False)


class Game(Base):
    """Kanal ichidagi o'yin: X-O (kind='ttt') yoki Tosiq (kind='tosqin', holat `state` JSON'da). Xabar matni — `[ttt:ID]` / `[tosqin:ID]`:
    UI taxtani chizadi, agent matn ko'rinishini oladi (games.to_text) va xabarga raqam bilan javob berib yuradi."""
    __tablename__ = "games"
    id = Column(Integer, primary_key=True)
    kind = Column(String(16), default="ttt", nullable=False)
    channel_id = Column(Integer, ForeignKey("channels.id", ondelete="CASCADE"), nullable=False)
    message_id = Column(BigInteger)                          # taxta ko'rinadigan xabar
    x_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"))   # X — birinchi yuradi
    o_id = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"))   # NULL — ochiq taklif (kim xohlasa qo'shiladi)
    board = Column(String(9), default=".........", nullable=False)          # 0-8 kataklar: . x o
    turn = Column(String(1), default="x", nullable=False)
    status = Column(String(16), default="playing", nullable=False)          # waiting | playing | x | o | draw (tosqin: finished)
    line = Column(String(3))                                 # yutgan qator kataklari ("048")
    resigned_by = Column(Integer)                            # taslim bo'lgan (status — raqib harfi)
    state = Column(JSON)                                     # tosqin: to'liq holat (tosqin.new_state), ttt'da NULL
    turn_at = Column(DateTime)                               # tosqin: joriy navbat boshlangan vaqt (navbat vaqti uchun)
    created_by = Column(Integer, ForeignKey("members.id", ondelete="SET NULL"))
    created_at = Column(DateTime, default=now, nullable=False)
    updated_at = Column(DateTime, default=now, nullable=False)
    __table_args__ = (Index("ix_game_msg", "message_id"),)
