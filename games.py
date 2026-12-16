"""Kanal ichidagi o'yinlar: X-O (kind='ttt') va Tosiq (kind='tosqin', qoidalar — tosqin.py).

Xabar matni `[ttt:ID]` / `[tosqin:ID]`: UI uni taxta qilib chizadi (TicTacToe.tsx / Tosqin.tsx), agent/Telegram esa
matn ko'rinishini oladi (to_text). Agent o'yin xabariga javob yozib yuradi: send(reply_to=<xabar>, text="5" | "up" |
"wall h 3 2") — routers/messages.send buni ushlaydi (move_from_reply), oddiy xabar yaratilmaydi.
Agentni faqat uning navbati kelganda uyg'otamiz (Notification reason='mention', message_id = o'yin xabari).
"""
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

import tosqin as T
from hub import hub
from models import Channel, Game, Member, Message, Notification, Project

GAME_RX = re.compile(r"\[(ttt|tosqin):(\d{1,10})\]")
ONLY_GAME_RX = re.compile(r"^\s*\[(ttt|tosqin):(\d{1,10})\]\s*$")
CELL_RX = re.compile(r"^\s*(?:ttt\s*)?([1-9])\s*[.!]?\s*$", re.I)
LINES = ((0, 1, 2), (3, 4, 5), (6, 7, 8), (0, 3, 6), (1, 4, 7), (2, 5, 8), (0, 4, 8), (2, 4, 6))
REASON_UZ = {"reached goal": "maqsadga yetdi", "turn limit": "yurishlar limiti tugadi",
             "nobody can act": "hech kim yura olmaydi", "others resigned": "qolganlar taslim bo'ldi",
             "stopped": "to'xtatildi"}


def _iso(dt):
    return dt.isoformat() + "Z" if dt else None


def winner_of(board: str):
    for a, b, c in LINES:
        if board[a] != "." and board[a] == board[b] == board[c]:
            return board[a], f"{a}{b}{c}"
    return None, None


def player_of(g: Game, side: str) -> Optional[int]:
    return g.x_id if side == "x" else g.o_id


def current_player(g: Game) -> Optional[int]:
    """Navbat kimda (o'yin ketayotgan bo'lsa)."""
    if g.status != "playing":
        return None
    if g.kind == "tosqin":
        return g.state["seats"][g.state["turn"]]["member"]
    return player_of(g, g.turn)


def _who(members, mid):
    m = members.get(mid) if mid else None
    return {"name": m.name, "kind": m.kind} if m else None


def _name(m: Optional[Member]) -> str:
    if not m:
        return "?"
    return ("@" if m.kind == "agent" else "") + m.name


def game_json(g: Game, members: Dict[int, Member]) -> dict:
    out = {"id": g.id, "kind": g.kind, "channel_id": g.channel_id, "message_id": g.message_id,
           "status": g.status, "created_by": _who(members, g.created_by), "updated_at": _iso(g.updated_at)}
    if g.kind == "tosqin":
        st = g.state
        paths = T._paths(st)
        out["tosqin"] = {
            "size": st["size"], "players": st["players"], "timeout": st["timeout"], "turn": st["turn"],
            "ply": st["ply"], "max_plies": st["max_plies"], "walls": st["walls"],
            "winner": st["winner"], "reason": st["reason"], "turn_at": _iso(g.turn_at),
            "stopped_by": (members[st["stopped_by"]].name if st.get("stopped_by") in members else None),
            "seats": [{"member": _who(members, s["member"]), "side": s["side"], "letter": T.LETTERS[i],
                       "pos": s["pos"], "walls": s["walls"], "out": s["out"], "path": paths[i]}
                      for i, s in enumerate(st["seats"])],
            "legal": T.legal_steps(st, st["turn"]) if g.status == "playing" else {},
            "log": st["log"][-40:],
        }
        return out
    out.update({"x": _who(members, g.x_id), "o": _who(members, g.o_id), "board": g.board, "turn": g.turn,
                "line": g.line, "resigned": None if g.status == "stopped" else _who(members, g.resigned_by),
                "stopped_by": _who(members, g.resigned_by) if g.status == "stopped" else None, "moves": sum(c != "." for c in g.board)})
    return out


# ---------------------------------------------------------------- matn (agent/Telegram)
def _ttt_text(g: Game, members: Dict[int, Member]) -> str:
    cells = [("X" if c == "x" else "O" if c == "o" else str(i + 1)) for i, c in enumerate(g.board)]
    board = " / ".join(" ".join(cells[r * 3:r * 3 + 3]) for r in range(3))
    x, o = members.get(g.x_id), members.get(g.o_id)
    head = f"🎮 X-O #{g.id}: {_name(x)} (X) vs {_name(o) if o else 'kutilmoqda'} (O) · taxta: {board}"
    if g.status == "waiting":
        return head + " · raqib kutilmoqda"
    if g.status == "playing":
        turn = members.get(player_of(g, g.turn))
        return (head + f" · navbat: {_name(turn)} ({g.turn.upper()}) — yurish: ↩{g.message_id} ga bo'sh katak "
                "raqami (1-9) bilan javob yozing")
    if g.status == "draw":
        return head + " · tugadi: durang"
    if g.status == "stopped":
        return head + f" · tugatildi ({_name(members.get(g.resigned_by))} to'xtatdi, g'olibsiz) — boshqa yurish kerak emas"
    w = members.get(player_of(g, g.status))
    return head + f" · tugadi: {_name(w)} yutdi" + (" (raqib taslim bo'ldi)" if g.resigned_by else "")


def _tosqin_text(g: Game, members: Dict[int, Member]) -> str:
    """1-qator — eng muhimi (inbox'da qisqartirilsa ham qoladi): navbat, mumkin yurishlar, qanday javob berish.
    Keyin o'yinchilar, devorlar, ASCII taxta va qisqa qoidalar (`get` bilan to'liq)."""
    st, mid = g.state, g.message_id
    n = st["size"]
    paths = T._paths(st)
    letter = lambda i: T.LETTERS[i]  # noqa: E731
    head = f"🎮 tosiq #{g.id} ({n}×{n}, yurish {st['ply']}/{st['max_plies']})"
    if g.status == "waiting":
        free = sum(1 for s in st["seats"] if not s["member"])
        line1 = f"{head}: {free} ta o'rin bo'sh — odamlar qo'shilishi kutilmoqda"
    elif g.status == "playing":
        i = st["turn"]
        legal = " ".join(f"{d}{p}" for d, p in T.legal_steps(st, i).items()) or "yo'q"
        dl = ""
        if st["timeout"] and g.turn_at:
            dl = f", {st['timeout']} s ichida"
        line1 = (f"{head}: navbat {_name(members.get(st['seats'][i]['member']))}={letter(i)}{dl} — qadamlar: {legal}; "
                 f"javob ↩{mid}: up|down|left|right, to R C yoki wall h|v R C · taxta: get {mid}")
    else:
        w = st["winner"]
        res = (f"{_name(members.get(st['seats'][w]['member']))}={letter(w)} yutdi" if w is not None else "durang")
        line1 = f"{head}: tugadi — {res} ({REASON_UZ.get(st['reason'], st['reason'])})"
        if st["reason"] == "stopped":
            line1 = f"{head}: tugatildi ({_name(members.get(st.get('stopped_by')))} to'xtatdi, g'olibsiz) — boshqa yurish kerak emas"
    players = []
    for i, s in enumerate(st["seats"]):
        who = _name(members.get(s["member"])) if s["member"] else "(bo'sh)"
        if s["out"]:
            players.append(f"{letter(i)} {who} — chiqdi")
        else:
            players.append(f"{letter(i)} {who} {s['side']}→{T.GOAL_TEXT[s['side']]} {s['pos']} devor {s['walls']} yo'l {paths[i]}")
    walls = " ".join(f"{o}({r},{c})" for o, r, c in st["walls"]) or "yo'q"
    rules = ("qoidalar: navbatda yo 1 katak yuriladi (diagonal yo'q; oldingi katakda piyoda bo'lsa ustidan sakraladi, "
             "faqat devor/chet to'xtatadi), yo 2 katak uzun devor qo'yiladi: h R C — R|R+1 qatorlar orasini C,C+1 "
             f"ustunlarda, v R C — C|C+1 ustunlar orasini R,R+1 qatorlarda yopadi (R,C 0..{n - 2}); devorlar "
             "kesishmaydi, ustma-ust tushmaydi, hech kimning yo'lini butunlay yopmaydi. Qarama-qarshi chetga birinchi "
             "yetgan yutadi. Raqib yo'lini uzaytiring, o'zingiznikini emas.")
    return "\n".join([line1, "o'yinchilar: " + " · ".join(players), f"devorlar: {walls}",
                      "```", T.ascii_board(st), "```", rules])


def text_of(g: Game, members: Dict[int, Member]) -> str:
    return _tosqin_text(g, members) if g.kind == "tosqin" else _ttt_text(g, members)


def move_reply(g: Game, members: Dict[int, Member]) -> str:
    """Yurishdan keyin agentga qaytadigan qisqa javob (Tosiq'da taxtasiz — keyingi navbatda baribir uyg'onadi)."""
    t = text_of(g, members)
    return "\n".join(t.split("\n")[:2]) if g.kind == "tosqin" else t


def to_text(body: str) -> str:
    """`[ttt:N]` / `[tosqin:N]` → o'yin holati matni (mavjud bo'lmasa o'zgarmaydi)."""
    if "[ttt:" not in (body or "") and "[tosqin:" not in (body or ""):
        return body
    from db import SessionLocal
    db = SessionLocal()
    try:
        ids = [int(i) for _, i in GAME_RX.findall(body)]
        games = {g.id: g for g in db.query(Game).filter(Game.id.in_(ids)).all()}
        members = {m.id: m for m in db.query(Member).all()} if games else {}

        def rep(m):
            g = games.get(int(m.group(2)))
            return text_of(g, members) if g and g.kind == m.group(1) else m.group(0)
        return GAME_RX.sub(rep, body)
    finally:
        db.close()


# ---------------------------------------------------------------- holat o'zgarishi
def _push(db: Session, g: Game):
    """Hammaga yangi holat (WS); navbat agentga kelsa — uni uyg'otamiz, eski o'yin bildirishnomalari o'qilgan."""
    from services import members_map
    g.updated_at = datetime.utcnow()
    if g.kind == "tosqin":
        flag_modified(g, "state")
        if g.status == "playing" and T.finished(g.state):
            g.status = "finished"
    members = members_map(db)
    (db.query(Notification).filter(Notification.message_id == g.message_id, Notification.seen.is_(False))
     .update({"seen": True}, synchronize_session=False))
    nxt = members.get(current_player(g))
    if nxt and nxt.kind == "agent" and not nxt.deleted_at:
        db.add(Notification(member_id=nxt.id, channel_id=g.channel_id, message_id=g.message_id, reason="mention"))
        hub.queue(db, wake=[nxt.id])
    hub.queue(db, {"t": "game", "game": game_json(g, members)})


def _check_channel(db: Session, g: Game):
    ch = db.get(Channel, g.channel_id)
    if ch and ch.archived_at:
        raise HTTPException(423, "kanal arxivlangan")


def _post(db: Session, me: Member, p: Project, ch: Channel, g: Game, humans: List[Member], reply_to=None):
    """O'yin xabari. Odam raqiblar — oddiy mention (bildirishnoma, toast); agentlar — faqat navbati kelganda (_push),
    suhbat ochilmaydi."""
    from services import post_message
    msg = post_message(db, me, p, ch, f"[{g.kind}:{g.id}]", reply_to=reply_to, extra_to=humans or None)
    g.message_id = msg.id
    _push(db, g)
    return g


# ---------------------------------------------------------------- X-O
def create(db: Session, me: Member, p: Project, ch: Channel, opponent: Optional[Member],
           me_first: bool = True, reply_to: Optional[int] = None) -> Game:
    if me.kind != "human":
        raise HTTPException(403, "o'yinni faqat odam boshlaydi (agent raqib bo'la oladi)")
    if opponent and opponent.id == me.id:
        raise HTTPException(422, "o'zingiz bilan o'ynay olmaysiz")
    if opponent and opponent.deleted_at:
        raise HTTPException(404, "bunday a'zo yo'q")
    x, o = (me.id, opponent.id if opponent else None) if me_first or not opponent else (opponent.id, me.id)
    g = Game(kind="ttt", channel_id=ch.id, x_id=x, o_id=o, board=".........", turn="x",
             status="playing" if opponent else "waiting", created_by=me.id,
             created_at=datetime.utcnow(), updated_at=datetime.utcnow())
    db.add(g)
    db.flush()
    return _post(db, me, p, ch, g, [opponent] if opponent and opponent.kind == "human" else [], reply_to)


def join(db: Session, me: Member, g: Game) -> Game:
    if me.kind != "human":
        raise HTTPException(403, "ochiq o'yinga faqat odam qo'shiladi")
    if g.status != "waiting":
        raise HTTPException(409, "bu o'yinda bo'sh o'rin yo'q")
    if g.kind == "tosqin":
        seats = g.state["seats"]
        if any(s["member"] == me.id for s in seats):
            raise HTTPException(409, "siz allaqachon shu o'yindasiz")
        free = next(s for s in seats if not s["member"])
        free["member"] = me.id
        if all(s["member"] for s in seats):
            g.status, g.turn_at = "playing", datetime.utcnow()
        _push(db, g)
        return g
    if me.id == g.x_id:
        raise HTTPException(422, "o'zingiz bilan o'ynay olmaysiz")
    g.o_id, g.status = me.id, "playing"
    _push(db, g)
    return g


def move(db: Session, me: Member, g: Game, cell: int) -> Game:
    if g.kind != "ttt":
        raise HTTPException(422, "bu X-O emas")
    if g.status == "waiting":
        raise HTTPException(409, "raqib hali qo'shilmadi")
    if g.status != "playing":
        raise HTTPException(409, "o'yin tugagan")
    if me.id not in (g.x_id, g.o_id):
        raise HTTPException(403, "siz bu o'yinda qatnashmaysiz")
    if player_of(g, g.turn) != me.id:
        raise HTTPException(409, "hozir raqibning navbati")
    if not 0 <= cell <= 8:
        raise HTTPException(422, "katak 1 dan 9 gacha")
    if g.board[cell] != ".":
        raise HTTPException(409, f"{cell + 1}-katak band — bo'sh katakni tanlang")
    _check_channel(db, g)
    g.board = g.board[:cell] + g.turn + g.board[cell + 1:]
    w, line = winner_of(g.board)
    if w:
        g.status, g.line = w, line
    elif "." not in g.board:
        g.status = "draw"
    else:
        g.turn = "o" if g.turn == "x" else "x"
    _push(db, g)
    return g


def _seat_of(g: Game, me: Member) -> Optional[int]:
    return next((i for i, s in enumerate(g.state["seats"]) if s["member"] == me.id), None)


def resign(db: Session, me: Member, g: Game) -> Game:
    if g.kind == "tosqin":
        seat = _seat_of(g, me)
        if seat is None:
            raise HTTPException(403, "siz bu o'yinda qatnashmaysiz")
        if g.status == "waiting":                  # boshlanmagan o'yindan chiqish — o'rin bo'shaydi
            if g.created_by == me.id:
                g.state["reason"], g.status = "stopped", "finished"
            else:
                g.state["seats"][seat]["member"] = None
        elif g.status == "playing":
            g.state = T.resign(g.state, seat)
            g.turn_at = datetime.utcnow()
        else:
            raise HTTPException(409, "o'yin tugagan")
        _push(db, g)
        return g
    if g.status not in ("playing", "waiting"):
        raise HTTPException(409, "o'yin tugagan")
    if me.id not in (g.x_id, g.o_id):
        raise HTTPException(403, "siz bu o'yinda qatnashmaysiz")
    if g.status == "waiting":                 # raqibsiz taklifni bekor qilish
        g.status, g.resigned_by = "draw", me.id
    else:
        g.status, g.resigned_by = ("o" if me.id == g.x_id else "x"), me.id
    _push(db, g)
    return g


def stop(db: Session, me: Member, g: Game) -> Game:
    """O'yinni tugatish (UI "O'yinni tugatish"): boshlagan odam yoki admin, o'zi o'ynayotgan bo'lsa ham — g'olibsiz.
    Tosiq: status finished, state.reason=stopped, state.stopped_by. X-O: status stopped, resigned_by = kim tugatdi."""
    if me.kind != "human" or (g.created_by != me.id and not me.is_admin):
        raise HTTPException(403, "o'yinni boshlagan odam (yoki admin) tugatadi")
    if g.kind == "tosqin":
        if g.status == "finished":
            raise HTTPException(409, "o'yin tugagan")
        g.state["reason"], g.state["stopped_by"], g.status = "stopped", me.id, "finished"
    else:
        if g.status not in ("playing", "waiting"):
            raise HTTPException(409, "o'yin tugagan")
        g.status, g.resigned_by = "stopped", me.id
    _push(db, g)
    return g


def rematch(db: Session, me: Member, g: Game) -> Game:
    if me.kind != "human":
        raise HTTPException(403, "qayta o'yinni odam boshlaydi")
    ch = db.get(Channel, g.channel_id)
    p = db.get(Project, ch.project_id)
    if g.kind == "tosqin":
        if g.status != "finished":
            raise HTTPException(409, "o'yin hali tugamagan")
        st = g.state
        if me.id not in [s["member"] for s in st["seats"]] and g.created_by != me.id:
            raise HTTPException(403, "siz bu o'yinda qatnashmagansiz")
        ids = [s["member"] for s in st["seats"]]
        ids = ids[1:] + ids[:1]                    # o'rinlar aylanadi: kim birinchi yurgan bo'lsa, endi oxirida
        return create_tosqin(db, me, p, ch, ids, st["size"], st["timeout"], reply_to=g.message_id)
    if g.status in ("playing", "waiting"):
        raise HTTPException(409, "o'yin hali tugamagan")
    if me.id not in (g.x_id, g.o_id):
        raise HTTPException(403, "siz bu o'yinda qatnashmaysiz")
    other_id = g.o_id if me.id == g.x_id else g.x_id
    other = db.get(Member, other_id) if other_id else None
    # harflar almashadi: oldin O bo'lgan endi birinchi yuradi
    return create(db, me, p, ch, other, me_first=(me.id == g.o_id), reply_to=g.message_id)


# ---------------------------------------------------------------- tosqin
def create_tosqin(db: Session, me: Member, p: Project, ch: Channel, seat_ids: List[Optional[int]], size: int = 8,
                  timeout: int = 600, reply_to: Optional[int] = None) -> Game:
    """seat_ids — o'rinlar tartibida (S, N / S, W, N / S, W, N, E) a'zo id'lari; None — bo'sh (odam qo'shiladi)."""
    if me.kind != "human":
        raise HTTPException(403, "o'yinni faqat odam boshlaydi (agentlar o'yinchi bo'la oladi)")
    real = [i for i in seat_ids if i]
    if len(real) != len(set(real)):
        raise HTTPException(422, "bitta a'zo ikki o'rinda o'ynay olmaydi")
    members = {m.id: m for m in db.query(Member).filter(Member.id.in_(real), Member.deleted_at.is_(None))} if real else {}
    if len(members) != len(real):
        raise HTTPException(404, "o'yinchilardan biri topilmadi")
    if timeout and timeout < 30:
        raise HTTPException(422, "navbat vaqti kamida 30 soniya (yoki 0 — cheksiz)")
    try:
        st = T.new_state(int(size), list(seat_ids), timeout=min(int(timeout), 86400))
    except T.RuleError as e:
        raise HTTPException(422, str(e))
    full = all(seat_ids)
    g = Game(kind="tosqin", channel_id=ch.id, state=st, status="playing" if full else "waiting",
             turn_at=datetime.utcnow() if full else None, created_by=me.id,
             created_at=datetime.utcnow(), updated_at=datetime.utcnow())
    db.add(g)
    db.flush()
    humans = [m for m in members.values() if m.kind == "human" and m.id != me.id]
    return _post(db, me, p, ch, g, humans, reply_to)


def act_tosqin(db: Session, me: Member, g: Game, action: str, args: tuple) -> Game:
    """action: move (yo'nalish) | to (r, c) | wall (o, r, c)."""
    if g.kind != "tosqin":
        raise HTTPException(422, "bu Tosiq o'yini emas")
    if g.status == "waiting":
        raise HTTPException(409, "match has not started yet — o'rinlar to'lmagan")
    if g.status != "playing":
        raise HTTPException(409, "the match is over")
    seat = _seat_of(g, me)
    if seat is None:
        raise HTTPException(403, "siz bu o'yinda qatnashmaysiz")
    _check_channel(db, g)
    st = g.state
    try:
        if action == "move":
            T.move(st, seat, direction=args[0])
        elif action == "to":
            T.move(st, seat, to=list(args))
        elif action == "wall":
            T.place_wall(st, seat, *args)
        else:
            raise T.RuleError("unknown action")
    except T.RuleError as e:
        legal = " ".join(f"{d}{p}" for d, p in T.legal_steps(st, seat).items()) if st["turn"] == seat else ""
        raise HTTPException(409, str(e) + (f" (mumkin qadamlar: {legal})" if legal else ""))
    g.state, g.turn_at = st, datetime.utcnow()
    _push(db, g)
    return g


def sweep_timeouts(db: Session) -> int:
    """Navbat vaqti o'tgan Tosiq o'yinlari — navbat keyingisiga o'tadi (main._sweep, 30 s da bir)."""
    now = datetime.utcnow()
    n = 0
    for g in db.query(Game).filter(Game.kind == "tosqin", Game.status == "playing").all():
        t = (g.state or {}).get("timeout") or 0
        if t and g.turn_at and now - g.turn_at > timedelta(seconds=t):
            g.state = T.pass_turn(g.state, "timeout")
            g.turn_at = now
            _push(db, g)
            n += 1
    if n:
        db.commit()
    return n


# ---------------------------------------------------------------- javob orqali yurish
def move_from_reply(db: Session, me: Member, ch: Channel, reply_to: Optional[int], text: str) -> Optional[Game]:
    """O'yin xabariga javob: X-O da "5", Tosiq'da "up" / "to 5 4" / "wall h 3 2" — yurish.
    O'yin xabari bo'lmasa yoki matn buyruq emas — None (oddiy xabar yuboriladi)."""
    if not reply_to:
        return None
    parent = db.get(Message, reply_to)
    if not parent or parent.channel_id != ch.id:
        return None
    gm = ONLY_GAME_RX.match(parent.body or "")
    if not gm:
        return None
    g = db.get(Game, int(gm.group(2)))
    if not g:
        return None
    if g.kind == "tosqin":
        cmd = T.parse_command(text)
        if not cmd or _seat_of(g, me) is None:
            return None
        return act_tosqin(db, me, g, *cmd)
    m = CELL_RX.match(text or "")
    if not m or me.id not in (g.x_id, g.o_id):
        return None
    return move(db, me, g, int(m.group(1)) - 1)
