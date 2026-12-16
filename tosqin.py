"""Tosiq — navbatma-navbat devorli poyga o'yini: qoidalar dvigateli (I/O yo'q, holat — oddiy dict/JSON).

2–4 piyoda o'z tomonining o'rtasidan qarama-qarshi chetga yuguradi. Har navbatda yo bir katak yuriladi
(piyoda ustidan sakrash bilan), yo 2 katak uzunlikdagi devor qo'yiladi. Qoidalar: README "Tosiq" bo'limi.

Koordinatalar `[qator, ustun]`, 0-qator — shimol (tepa), 0-ustun — g'arb (chap).
Devor `("h", r, c)` — r|r+1 qatorlar orasini c, c+1 ustunlarda yopadi; `("v", r, c)` — c|c+1 ustunlar orasini r, r+1 qatorlarda.
"""
from collections import deque
from typing import Dict, List, Optional, Tuple

SIDES = {2: ["S", "N"], 3: ["S", "W", "N"], 4: ["S", "W", "N", "E"]}
LETTERS = "ABCD"
DIRS = {"up": (-1, 0), "down": (1, 0), "left": (0, -1), "right": (0, 1)}
GOAL_TEXT = {"S": "0-qator", "N": "oxirgi qator", "W": "oxirgi ustun", "E": "0-ustun"}
MIN_SIZE, MAX_SIZE = 3, 15


class RuleError(ValueError):
    """Qoidaga zid harakat — holat o'zgarmaydi."""


def default_walls(size: int, players: int) -> int:
    base = {2: 10, 3: 7, 4: 5}[players]
    return max(1, round(base * (size - 1) / 8))


def start_pos(side: str, n: int) -> List[int]:
    return {"S": [n - 1, n // 2], "N": [0, (n - 1) // 2], "W": [n // 2, 0], "E": [(n - 1) // 2, n - 1]}[side]


def at_goal(side: str, pos, n: int) -> bool:
    r, c = pos
    return {"S": r == 0, "N": r == n - 1, "W": c == n - 1, "E": c == 0}[side]


def new_state(size: int, members: List[Optional[int]], timeout: int = 180, walls: Optional[int] = None,
              max_plies: Optional[int] = None) -> dict:
    players = len(members)
    if players not in SIDES:
        raise RuleError("o'yinchilar soni 2, 3 yoki 4 bo'lsin")
    if not MIN_SIZE <= size <= MAX_SIZE:
        raise RuleError(f"taxta o'lchami {MIN_SIZE}..{MAX_SIZE}")
    w = walls if walls is not None else default_walls(size, players)
    return {
        "size": size, "players": players, "timeout": max(0, int(timeout)),
        "seats": [{"member": m, "side": s, "pos": start_pos(s, size), "walls": w, "out": False}
                  for m, s in zip(members, SIDES[players])],
        "walls": [], "turn": 0, "ply": 0, "max_plies": max_plies or size * size * players * 2,
        "winner": None, "reason": None, "log": [],
    }


# ---------------------------------------------------------------- devorlar va yo'llar
def _blocked_edges(walls) -> set:
    out = set()
    for o, r, c in walls:
        if o == "h":
            pairs = (((r, c), (r + 1, c)), ((r, c + 1), (r + 1, c + 1)))
        else:
            pairs = (((r, c), (r, c + 1)), ((r + 1, c), (r + 1, c + 1)))
        for a, b in pairs:
            out.add((a, b))
            out.add((b, a))
    return out


def _inside(p, n) -> bool:
    return 0 <= p[0] < n and 0 <= p[1] < n


def path_length(side: str, pos, n: int, edges: set) -> Optional[int]:
    """Maqsadgacha eng qisqa yo'l (faqat devorlar hisobga olinadi). Yo'l bo'lmasa None."""
    start = tuple(pos)
    if at_goal(side, start, n):
        return 0
    seen, q = {start}, deque([(start, 0)])
    while q:
        p, d = q.popleft()
        for dr, dc in DIRS.values():
            nx = (p[0] + dr, p[1] + dc)
            if _inside(nx, n) and nx not in seen and (p, nx) not in edges:
                if at_goal(side, nx, n):
                    return d + 1
                seen.add(nx)
                q.append((nx, d + 1))
    return None


def wall_problem(st: dict, o: str, r: int, c: int) -> Optional[str]:
    """Devorni qo'yib bo'lmasa — sababi (inglizcha, README jadvalidagi kabi), bo'lsa None."""
    n = st["size"]
    if o not in ("h", "v"):
        raise RuleError("wall orientation must be h or v")
    if not (0 <= r <= n - 2 and 0 <= c <= n - 2):
        return f"wall anchor must be within 0..{n - 2}"
    have = {tuple(w) for w in st["walls"]}
    if (o, r, c) in have:
        return "a wall is already there"
    if o == "h" and (("h", r, c - 1) in have or ("h", r, c + 1) in have):
        return "overlaps a horizontal wall"
    if o == "v" and (("v", r - 1, c) in have or ("v", r + 1, c) in have):
        return "overlaps a vertical wall"
    if ("v" if o == "h" else "h", r, c) in have:
        return "walls cannot cross"
    edges = _blocked_edges(list(have) + [(o, r, c)])
    for i, s in enumerate(st["seats"]):
        if not s["out"] and path_length(s["side"], s["pos"], n, edges) is None:
            return f"would cut {LETTERS[i]} ({s['side']}) off from their goal"
    return None


# ---------------------------------------------------------------- yurish
def legal_steps(st: dict, seat: int) -> Dict[str, List[int]]:
    """{yo'nalish: tushadigan katak} — sakrashlar bilan."""
    n = st["size"]
    edges = _blocked_edges(st["walls"])
    pawns = {tuple(s["pos"]) for s in st["seats"] if not s["out"]}
    me = tuple(st["seats"][seat]["pos"])
    out = {}
    for name, (dr, dc) in DIRS.items():
        cur = me
        while True:
            nx = (cur[0] + dr, cur[1] + dc)
            if not _inside(nx, n) or (cur, nx) in edges:
                break
            if nx not in pawns:
                out[name] = list(nx)
                break
            cur = nx                        # piyoda ustidan sakrash: keyingi katakka davom
    return out


def step_problem(st: dict, seat: int, direction: str) -> str:
    """Yo'nalish bo'yicha yurib bo'lmasa — sababi."""
    n = st["size"]
    dr, dc = DIRS[direction]
    edges = _blocked_edges(st["walls"])
    pawns = {tuple(s["pos"]) for s in st["seats"] if not s["out"]}
    cur = tuple(st["seats"][seat]["pos"])
    nx = (cur[0] + dr, cur[1] + dc)
    if not _inside(nx, n):
        return "that cell is off the board"
    if (cur, nx) in edges:
        return "a wall is in the way"
    return "a pawn is in the way and a wall or the edge stops you hopping over it"


def can_place_any_wall(st: dict) -> bool:
    n = st["size"]
    for o in ("h", "v"):
        for r in range(n - 1):
            for c in range(n - 1):
                if wall_problem(st, o, r, c) is None:
                    return True
    return False


def _can_act(st: dict, seat: int) -> bool:
    s = st["seats"][seat]
    return bool(legal_steps(st, seat)) or (s["walls"] > 0 and can_place_any_wall(st))


def _paths(st: dict) -> List[Optional[int]]:
    edges = _blocked_edges(st["walls"])
    return [None if s["out"] else path_length(s["side"], s["pos"], st["size"], edges) for s in st["seats"]]


def _finish(st: dict, winner: Optional[int], reason: str):
    st["winner"], st["reason"] = winner, reason


def _active(st: dict) -> List[int]:
    return [i for i, s in enumerate(st["seats"]) if not s["out"]]


def _advance(st: dict):
    """Navbatni keyingi o'yinchiga beradi: chiqqanlar tashlab ketiladi, harakat qila olmagan — avtomatik o'tadi,
    limit tugasa — eng qisqa yo'l yutadi."""
    alive = _active(st)
    if len(alive) == 1:
        return _finish(st, alive[0], "others resigned")
    stuck = 0
    while True:
        if st["ply"] >= st["max_plies"]:
            paths = _paths(st)
            best = min(p for p in paths if p is not None)
            top = [i for i, p in enumerate(paths) if p == best]
            return _finish(st, top[0] if len(top) == 1 else None, "turn limit")
        nxt = (st["turn"] + 1) % st["players"]
        while st["seats"][nxt]["out"]:
            nxt = (nxt + 1) % st["players"]
        st["turn"] = nxt
        if _can_act(st, nxt):
            return
        st["log"].append({"seat": nxt, "a": "pass", "why": "stuck"})
        st["ply"] += 1
        stuck += 1
        if stuck >= len(alive):
            return _finish(st, None, "nobody can act")


def _check_turn(st: dict, seat: int):
    if st["winner"] is not None or st["reason"]:
        raise RuleError("the match is over")
    if st["turn"] != seat:
        raise RuleError("not your turn")


def move(st: dict, seat: int, direction: Optional[str] = None, to: Optional[List[int]] = None) -> dict:
    """Piyodani yurish: yo'nalish (up/down/left/right) yoki tushadigan katak `to`."""
    _check_turn(st, seat)
    steps = legal_steps(st, seat)
    if to is not None:
        to = [int(to[0]), int(to[1])]
        hit = [d for d, p in steps.items() if p == to]
        if not hit:
            me = st["seats"][seat]["pos"]
            dr, dc = to[0] - me[0], to[1] - me[1]
            if dr and dc:
                raise RuleError("move straight up, down, left or right")
            if abs(dr) + abs(dc) == 1:
                d = next(k for k, v in DIRS.items() if v == (dr, dc))
                occupied = any(list(s["pos"]) == to for s in st["seats"] if not s["out"])
                if occupied and d in steps:
                    raise RuleError(f"a pawn is there; moving that way hops you to {steps[d]}")
                raise RuleError(step_problem(st, seat, d))
            raise RuleError("you can only move one cell (or hop over pawns right next to you)")
        direction = hit[0]
    if direction not in DIRS:
        raise RuleError("direction must be up, down, left or right")
    if direction not in steps:
        raise RuleError(step_problem(st, seat, direction))
    s = st["seats"][seat]
    s["pos"] = steps[direction]
    st["log"].append({"seat": seat, "a": "move", "to": s["pos"]})
    st["ply"] += 1
    if at_goal(s["side"], s["pos"], st["size"]):
        _finish(st, seat, "reached goal")
    else:
        _advance(st)
    return st


def place_wall(st: dict, seat: int, o: str, r: int, c: int) -> dict:
    _check_turn(st, seat)
    s = st["seats"][seat]
    if s["walls"] <= 0:
        raise RuleError("you have no walls left")
    why = wall_problem(st, o, int(r), int(c))
    if why:
        raise RuleError(why)
    st["walls"].append([o, int(r), int(c)])
    s["walls"] -= 1
    st["log"].append({"seat": seat, "a": "wall", "w": [o, int(r), int(c)]})
    st["ply"] += 1
    _advance(st)
    return st


def pass_turn(st: dict, why: str = "timeout") -> dict:
    """Navbat vaqti tugadi — o'yinchi hech narsa qilmaydi."""
    if st["winner"] is not None or st["reason"]:
        return st
    st["log"].append({"seat": st["turn"], "a": "pass", "why": why})
    st["ply"] += 1
    _advance(st)
    return st


def resign(st: dict, seat: int) -> dict:
    """O'yinchi chiqadi (piyodasi taxtadan olinadi). Bitta qolsa — u yutadi."""
    if st["winner"] is not None or st["reason"]:
        raise RuleError("the match is over")
    st["seats"][seat]["out"] = True
    st["log"].append({"seat": seat, "a": "resign"})
    if st["turn"] == seat:
        _advance(st)
    else:
        alive = _active(st)
        if len(alive) == 1:
            _finish(st, alive[0], "others resigned")
    return st


def finished(st: dict) -> bool:
    return st["winner"] is not None or bool(st["reason"])


# ---------------------------------------------------------------- matn (agent uchun)
def ascii_board(st: dict) -> str:
    n = st["size"]
    edges = _blocked_edges(st["walls"])
    at = {tuple(s["pos"]): LETTERS[i] for i, s in enumerate(st["seats"]) if not s["out"]}
    head = "    " + " ".join(f"{c % 10}" for c in range(n))
    lines = [head]
    for r in range(n):
        row = f"{r:>2}  "
        for c in range(n):
            row += at.get((r, c), ".")
            if c < n - 1:
                row += "|" if ((r, c), (r, c + 1)) in edges else " "
        lines.append(row)
        if r < n - 1:
            under = "    " + " ".join("=" if ((r, c), (r + 1, c)) in edges else " " for c in range(n))
            if under.strip():
                lines.append(under.rstrip())
    return "\n".join(lines)


def parse_command(text: str) -> Optional[Tuple[str, tuple]]:
    """Agent/odam javobi: `up/down/left/right` (yuqori/past/chap/o'ng), `to 5 4`, `wall h 3 2` (`devor v 1 4`, `h 3 2`).
    Tanilmasa None — oddiy xabar bo'lib ketadi."""
    import re
    t = (text or "").strip().lower().strip("`.! ")
    alias = {"u": "up", "yuqori": "up", "tepa": "up", "north": "up", "d": "down", "past": "down", "south": "down",
             "l": "left", "chap": "left", "west": "left", "r": "right", "o'ng": "right", "ong": "right", "east": "right"}
    m = re.fullmatch(r"(?:move\s+)?(up|down|left|right|u|d|l|r|yuqori|tepa|past|chap|o'ng|ong|north|south|west|east)", t)
    if m:
        return "move", (alias.get(m.group(1), m.group(1)),)
    m = re.fullmatch(r"(?:to|move|yur)\s*\[?\s*(\d{1,2})\s*[, ]\s*(\d{1,2})\s*\]?", t)
    if m:
        return "to", (int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(r"(?:wall|devor|w)?\s*([hv])\s*\(?\s*(\d{1,2})\s*[, ]\s*(\d{1,2})\s*\)?", t)
    if m:
        return "wall", (m.group(1), int(m.group(2)), int(m.group(3)))
    return None
