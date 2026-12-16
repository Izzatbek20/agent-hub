"""O'yinlar API: X-O va Tosqin. Mantiq — games.py, Tosiq qoidalari — tosqin.py."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

import games
from auth import current_member
from db import get_db
from models import Channel, Game, Member
from services import can_see, members_map, parse_addr

router = APIRouter(prefix="/api/games")


class GameIn(BaseModel):
    chan: str                         # "project/kanal"
    opponent: Optional[str] = None    # yo'q — ochiq taklif (kim xohlasa qo'shiladi)
    first: bool = True                # men X (birinchi yuraman)


class TosqinIn(BaseModel):
    chan: str
    seats: List[Optional[str]]        # o'rinlar tartibida (S, N / S, W, N / S, W, N, E) nomlar; null — bo'sh o'rin
    size: int = 8
    timeout: int = 600                # navbat vaqti, soniya (0 — cheksiz)


class MoveIn(BaseModel):
    cell: int                         # 1-9


class ActIn(BaseModel):
    action: str                       # move | to | wall
    dir: Optional[str] = None         # move: up/down/left/right
    to: Optional[List[int]] = None    # to: [qator, ustun]
    wall: Optional[List] = None       # wall: ["h"|"v", qator, ustun]


def _game(db: Session, gid: int, me: Member) -> Game:
    g = db.query(Game).filter(Game.id == gid).with_for_update().first()   # bir vaqtda ikki yurish bo'lmasin
    if not g or not can_see(me, db.get(Channel, g.channel_id)):          # begona DM'dagi o'yin — yo'qdek
        raise HTTPException(404, f"o'yin {gid} topilmadi")
    return g


def _out(db: Session, g: Game):
    db.commit()
    return games.game_json(g, members_map(db))


def _member(db: Session, name: str) -> Member:
    m = db.query(Member).filter(Member.name == name.lstrip("@").lower(), Member.deleted_at.is_(None)).first()
    if not m:
        raise HTTPException(404, f"'{name}' degan a'zo yo'q")
    return m


@router.get("")
def list_games(ids: str, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    want = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
    rows = db.query(Game).filter(Game.id.in_(want)).all() if want else []
    chans = {c.id: c for c in db.query(Channel).filter(Channel.id.in_({g.channel_id for g in rows}))} if rows else {}
    rows = [g for g in rows if can_see(me, chans.get(g.channel_id))]
    members = members_map(db)
    return [games.game_json(g, members) for g in rows]


@router.post("")
def create_game(body: GameIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, ch = parse_addr(db, body.chan, me)
    opp = _member(db, body.opponent) if body.opponent else None
    return _out(db, games.create(db, me, p, ch, opp, me_first=body.first))


@router.post("/tosqin")
def create_tosqin(body: TosqinIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    p, ch = parse_addr(db, body.chan, me)
    ids = [_member(db, n).id if n else None for n in body.seats]
    return _out(db, games.create_tosqin(db, me, p, ch, ids, body.size, body.timeout))


@router.post("/{gid}/move")
def move(gid: int, body: MoveIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return _out(db, games.move(db, me, _game(db, gid, me), body.cell - 1))


@router.post("/{gid}/act")
def act(gid: int, body: ActIn, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    if body.action == "move" and body.dir:
        args = (body.dir,)
    elif body.action == "to" and body.to and len(body.to) == 2:
        args = tuple(body.to)
    elif body.action == "wall" and body.wall and len(body.wall) == 3:
        args = (str(body.wall[0]), int(body.wall[1]), int(body.wall[2]))
    else:
        raise HTTPException(422, "action: move+dir | to+[r,c] | wall+[h|v,r,c]")
    return _out(db, games.act_tosqin(db, me, _game(db, gid, me), body.action, args))


@router.post("/{gid}/join")
def join(gid: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return _out(db, games.join(db, me, _game(db, gid, me)))


@router.post("/{gid}/resign")
def resign(gid: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return _out(db, games.resign(db, me, _game(db, gid, me)))


@router.post("/{gid}/stop")
def stop(gid: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return _out(db, games.stop(db, me, _game(db, gid, me)))


@router.post("/{gid}/rematch")
def rematch(gid: int, me: Member = Depends(current_member), db: Session = Depends(get_db)):
    return _out(db, games.rematch(db, me, _game(db, gid, me)))
