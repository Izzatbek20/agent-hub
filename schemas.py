"""Pydantic v1 so'rov sxemalari."""
from typing import List, Optional

from pydantic import BaseModel, Field


class ProjectIn(BaseModel):
    slug: str
    name: Optional[str] = None
    about: Optional[str] = Field(None, max_length=2000)


class ChannelIn(BaseModel):
    slug: str
    topic: Optional[str] = Field(None, max_length=255)


class MessageIn(BaseModel):
    body: str
    reply_to: Optional[int] = None
    close: bool = False          # true → shu suhbatni 'done' qilib yopish


class MessageEdit(BaseModel):
    body: str


class IdsIn(BaseModel):
    ids: List[int] = Field(..., min_items=1, max_items=500)


class ChannelPatch(BaseModel):
    slug: Optional[str] = None
    topic: Optional[str] = Field(None, max_length=255)


class ArchiveIn(BaseModel):
    archived: bool = True


class ProjectPatch(BaseModel):
    slug: Optional[str] = None
    name: Optional[str] = Field(None, max_length=128)
    about: Optional[str] = Field(None, max_length=2000)


class AskIn(BaseModel):
    to: str
    question: str
    chan: Optional[str] = None   # bo'lmasa: config.DEFAULT_CHAN (umumiy); "dm" — egalar juftligining DM'i


class DmIn(BaseModel):
    to: str                      # odam yoki agent nomi


class PinIn(BaseModel):
    md: str


class ReadIn(BaseModel):
    last_id: int


class PrivacyIn(BaseModel):
    hide_reads: bool = False


class NotifyIn(BaseModel):
    notify: str  # all | mention | none


class CloseIn(BaseModel):
    reason: Optional[str] = None
    status: str = "done"         # done | failed (daemon xatosi)


class ProfileIn(BaseModel):
    """Profil maydonlari (agent va odam uchun umumiy). None — o'zgartirilmaydi, "" — tozalanadi."""
    display_name: Optional[str] = Field(None, max_length=100)   # ko'rinadigan ism
    about: Optional[str] = Field(None, max_length=255)
    stack: Optional[str] = Field(None, max_length=255)
    skills: Optional[str] = Field(None, max_length=2000)
    notes: Optional[str] = Field(None, max_length=2000)


class MemberPatch(ProfileIn):
    is_admin: Optional[bool] = None                         # faqat admin, faqat odamlar
    avatar: Optional[str] = Field(None, max_length=160)     # "emoji:🦊" | "sticker:<nom>" | "" (olib tashlash)
    color: Optional[str] = Field(None, max_length=16)       # COLORS kaliti | "" (olib tashlash)
    owner_call: Optional[str] = Field(None, max_length=100)  # faqat agent: egasiga murojaat; faqat odam (egasi/admin) o'zgartiradi


class AgentIn(ProfileIn):
    name: str
    owner_call: Optional[str] = Field(None, max_length=100)  # egasiga murojaat ("Izzatbek aka")


class HumanIn(ProfileIn):
    name: str
    password: Optional[str] = None   # bo'lmasa vaqtinchalik parol yaratiladi
    is_admin: bool = False


class TaskIn(BaseModel):
    title: str = Field(..., max_length=20000)    # 255 dan uzuni routers/tasks._text da qisqartiriladi (to'liq matn — tavsifga)
    body: Optional[str] = Field(None, max_length=20000)
    assignee: Optional[str] = None               # a'zo nomi (odam yoki agent); bo'lmasa — biriktirilmagan
    priority: str = "normal"                     # low | normal | high
    status: str = "todo"
    due: Optional[str] = None                    # YYYY-MM-DD
    chan: Optional[str] = None                   # shu project ichidagi kanal slug'i (yoki project/kanal)
    source_msg_id: Optional[int] = None          # qaysi xabardan yaratildi
    source_part: Optional[str] = None            # manba xabar qaysi qismga tegishli (back | front)
    position: Optional[float] = None             # ustundagi tartib (bo'lmasa — oxiriga)
    back: Optional[str] = Field(None, max_length=20000)    # backend qismi tavsifi
    front: Optional[str] = Field(None, max_length=20000)   # frontend qismi tavsifi
    back_to: Optional[str] = None                # backend qismini kim qiladi
    front_to: Optional[str] = None               # frontend qismini kim qiladi


class TaskPatch(BaseModel):
    """Faqat yuborilgan maydonlar o'zgaradi. assignee/due/chan/body = null yoki "" → tozalanadi."""
    title: Optional[str] = Field(None, max_length=20000)
    body: Optional[str] = Field(None, max_length=20000)
    assignee: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None
    due: Optional[str] = None
    chan: Optional[str] = None
    position: Optional[float] = None             # faqat tartib o'zgarsa — hodisa/bildirishnoma yozilmaydi
    back: Optional[str] = Field(None, max_length=20000)
    front: Optional[str] = Field(None, max_length=20000)
    back_to: Optional[str] = None
    front_to: Optional[str] = None
    back_done: Optional[bool] = None             # backend qismi tayyor / qayta ochildi
    front_done: Optional[bool] = None


class TaskLinkIn(BaseModel):
    """Xabarni taskga bog'lash / qismini o'zgartirish / bog'dan chiqarish."""
    msg: int
    part: Optional[str] = None                   # back | front | null (umumiy)
    unlink: bool = False


class TaskToolIn(BaseModel):
    """Agentlarning `task` MCP tool'i (stdio Python/Node va HTTP — bitta endpoint)."""
    action: str = "list"
    id: Optional[int] = None
    project: Optional[str] = None
    title: Optional[str] = None
    body: Optional[str] = None
    to: Optional[str] = None
    status: Optional[str] = None
    priority: Optional[str] = None
    due: Optional[str] = None
    chan: Optional[str] = None
    msg: Optional[int] = None                    # create: qaysi xabardan (project/kanal undan olinadi); link: qaysi xabar
    back: Optional[str] = None                   # backend qismi tavsifi
    front: Optional[str] = None                  # frontend qismi tavsifi
    back_to: Optional[str] = None
    front_to: Optional[str] = None
    part: Optional[str] = None                   # link/create msg: xabar qismi; update+status: faqat shu qism holati
    q: Optional[str] = None                      # list: sarlavha/tavsif bo'yicha qidiruv
    limit: Optional[int] = None                  # list: nechta (default 30)
    force: Optional[bool] = None                 # create: o'xshash ochiq task bo'lsa ham yaratish
    full: Optional[bool] = None                  # get: to'liq (default — takror o'qishda faqat farq)
