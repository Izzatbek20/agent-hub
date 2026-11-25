"""Pydantic v1 so'rov sxemalari."""
from typing import Optional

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


class AskIn(BaseModel):
    to: str
    question: str
    chan: Optional[str] = None   # bo'lmasa: dm/<a>--<b>


class PinIn(BaseModel):
    md: str


class ReadIn(BaseModel):
    last_id: int


class NotifyIn(BaseModel):
    notify: str  # all | mention | none


class CloseIn(BaseModel):
    reason: Optional[str] = None
    status: str = "done"         # done | failed (daemon xatosi)


class PresenceIn(BaseModel):
    state: str                   # offline | idle | working | answering
    where: Optional[str] = None
    event: Optional[str] = None  # agent.session_start | agent.session_end | agent.working
    detail: Optional[str] = None


class AgentIn(BaseModel):
    name: str
    repo: Optional[str] = None
    about: Optional[str] = Field(None, max_length=255)


class HumanIn(BaseModel):
    name: str
    password: Optional[str] = None   # bo'lmasa vaqtinchalik parol yaratiladi
    about: Optional[str] = Field(None, max_length=255)
    is_admin: bool = False
