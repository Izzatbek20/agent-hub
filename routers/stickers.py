"""Stiker/GIF kutubxonasi: ro'yxat (odam va agent), yuklash/tahrir/o'chirish (odamlar), rasmni berish (/st/...)."""
import hashlib
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import PlainTextResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, undefer

import stickers as st
from auth import current_member, require_human
from db import SessionLocal, get_db
from hub import hub
from models import Member, Sticker
from services import iso

router = APIRouter()


def sticker_json(s: Sticker, members=None) -> dict:
    by = (members or {}).get(s.created_by) if s.created_by else None
    return {"name": s.name, "title": s.title, "pack": s.pack, "url": st.url_of(s), "mime": s.mime, "size": s.size,
            "created_by": by.name if by else None, "created_at": iso(s.created_at)}


def _can_edit(me: Member, s: Sticker) -> bool:
    return me.is_admin or (s.created_by is not None and s.created_by == me.id)


def _changed(db: Session):
    st.invalidate()
    hub.queue(db, {"t": "stickers"})


def check_name(name: str) -> str:
    name = (name or "").strip().lower()
    if not st.NAME_RX.match(name):
        raise HTTPException(422, "nom: 1-32 belgi, kichik lotin harf, raqam, - yoki _ (masalan: ok, kot-salom)")
    return name


def save_sticker(db: Session, me: Optional[Member], name: str, title: Optional[str], data: bytes,
                 pack: str = "custom", replace: bool = False) -> Sticker:
    """Yuklash va CLI seed uchun umumiy. replace=True — bor bo'lsa faylini almashtiradi."""
    name = check_name(name)
    if not data:
        raise HTTPException(422, "fayl bo'sh")
    if len(data) > st.MAX_BYTES:
        raise HTTPException(413, f"fayl {st.MAX_BYTES // 1024 // 1024} MB dan katta")
    mime = st.sniff(data)
    if not mime:
        raise HTTPException(415, "faqat GIF, PNG, WebP yoki JPEG")
    title = (title or "").strip()[:60] or None
    s = db.query(Sticker).filter(Sticker.name == name).first()
    if s and not replace:
        raise HTTPException(409, f"[:{name}:] nomli stiker allaqachon bor")
    if not s:
        s = Sticker(name=name, pack=pack, created_by=me.id if me else None)
        db.add(s)
    s.title, s.mime, s.data, s.size = title, mime, data, len(data)
    s.sha = hashlib.sha1(data).hexdigest()[:12]
    db.flush()
    return s


@router.get("/api/stickers")
def list_stickers(fmt: str = "json", me: Member = Depends(current_member), db: Session = Depends(get_db)):
    rows = (db.query(Sticker).filter(Sticker.pack != "avatar")      # shaxsiy avatar rasmlari ro'yxatda yo'q
            .order_by(Sticker.pack != "custom", Sticker.id).all())
    if fmt == "compact":     # agent: bitta qator, faqat nom va ma'nosi
        if not rows:
            return PlainTextResponse("stiker yo'q")
        items = "; ".join(f"{s.name}" + (f"={s.title}" if s.title else "") for s in rows)
        return PlainTextResponse("Stikerlar (xabarda [:nom:] deb yozing): " + items)
    from services import members_map
    members = members_map(db)
    return [{**sticker_json(s, members), "can_edit": _can_edit(me, s)} for s in rows]


@router.post("/api/stickers")
async def upload_sticker(request: Request, name: str, title: Optional[str] = None,
                         me: Member = Depends(require_human)):
    """Fayl so'rov tanasining o'zi (multipart emas): fetch(url, {method:'POST', body: file})."""
    data = await request.body()

    def work():
        db = SessionLocal()
        try:
            s = save_sticker(db, me, name, title, data)
            _changed(db)
            db.commit()
            return {**sticker_json(s), "created_by": me.name, "can_edit": True}
        finally:
            db.close()
    return await run_in_threadpool(work)


class StickerPatch(BaseModel):
    title: Optional[str] = Field(None, max_length=60)   # nom o'zgarmaydi — eski xabarlardagi [:nom:] buzilmasin


@router.patch("/api/stickers/{name}")
def patch_sticker(name: str, body: StickerPatch, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    s = db.query(Sticker).filter(Sticker.name == name).first()
    if not s:
        raise HTTPException(404, "stiker topilmadi")
    if not _can_edit(me, s):
        raise HTTPException(403, "faqat yuklagan odam yoki admin")
    if body.title is not None:
        s.title = body.title.strip() or None
    _changed(db)
    db.commit()
    return {**sticker_json(s, {me.id: me}), "can_edit": True}


@router.delete("/api/stickers/{name}")
def delete_sticker(name: str, me: Member = Depends(require_human), db: Session = Depends(get_db)):
    s = db.query(Sticker).filter(Sticker.name == name).first()
    if not s:
        raise HTTPException(404, "stiker topilmadi")
    if not _can_edit(me, s):
        raise HTTPException(403, "faqat yuklagan odam yoki admin")
    db.delete(s)
    _changed(db)
    db.commit()
    return {"ok": True}


@router.get("/st/{fname}", include_in_schema=False)
def sticker_file(fname: str, db: Session = Depends(get_db)):
    """Tokensiz (<img> header yubora olmaydi). URL'da ?v=sha — shuning uchun uzoq keshlanadi."""
    name = fname.rsplit(".", 1)[0]
    s = db.query(Sticker).options(undefer(Sticker.data)).filter(Sticker.name == name).first()
    if not s:
        raise HTTPException(404, "stiker topilmadi")
    return Response(s.data, media_type=s.mime,
                    headers={"Cache-Control": "public, max-age=31536000, immutable",
                             "X-Content-Type-Options": "nosniff",
                             "Content-Security-Policy": "default-src 'none'"})


# ------------------------------------------------------------------ standart to'plam (Google Noto Animated Emoji, CC BY 4.0)
NOTO_URL = "https://fonts.gstatic.com/s/e/notoemoji/latest/{code}/512.webp"
NOTO = [   # nom, kod, ma'nosi (agent shuni ko'radi — qisqa bo'lsin)
    ("ok", "1f44d", "tasdiq"), ("yoqmadi", "1f44e", "rad"), ("salom", "1f44b", "salom"),
    ("rahmat", "1f64f", "rahmat"), ("qarsak", "1f44f", "zo'r"), ("kelishdik", "1f91d", "kelishdik"),
    ("mushak", "1f4aa", "kuchli"), ("salyut", "1fae1", "tushundim"), ("kulgi", "1f602", "kulgili"),
    ("yiqilib-kulish", "1f923", "juda kulgili"), ("xursand", "1f600", "xursand"), ("tabassum", "1f60a", "mamnun"),
    ("hazil", "1f609", "hazil"), ("masxara", "1f61c", "masxara"), ("ajoyib", "1f60e", "ajoyib"),
    ("qoyil", "1f929", "qoyil"), ("sevgi", "1f60d", "yoqdi"), ("yurak", "2764_fe0f", "yurak"),
    ("quchoq", "1f917", "quchoq"), ("bayram", "1f973", "bayram"), ("tabrik", "1f389", "tabrik"),
    ("olov", "1f525", "olov"), ("100", "1f4af", "100%"), ("raketa", "1f680", "ishga tushdi"),
    ("chaqmoq", "26a1", "tez"), ("yulduz", "1f31f", "yulduz"), ("bajarildi", "2705", "bajarildi"),
    ("xato", "274c", "xato"), ("bug", "1f41b", "bug"), ("robot", "1f916", "robot"),
    ("oylash", "1f914", "o'ylayapman"), ("korish", "1f440", "ko'ryapman"), ("hayron", "1f62e", "hayron"),
    ("portlash", "1f92f", "miyam portladi"), ("shok", "1f631", "dahshat"), ("terlash", "1f605", "noqulay"),
    ("teskari", "1f643", "mayli"), ("kozni-aylantirish", "1f644", "voy-ey"), ("jim", "1f910", "jim"),
    ("eriyapman", "1fae0", "eriyapman"), ("xafa", "1f622", "xafa"), ("yigi", "1f62d", "yig'layapman"),
    ("jahl", "1f621", "jahlim chiqdi"), ("charchoq", "1f629", "charchadim"), ("uyqu", "1f634", "uyquim keldi"),
    ("kofe", "2615", "kofe"),
]


def seed_noto(db: Session) -> dict:
    """Yo'q stikerlarni yuklab oladi (internet kerak). Borlariga tegmaydi. Natija: {added, skipped, failed}."""
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor
    have = {n for (n,) in db.query(Sticker.name)}
    todo = [x for x in NOTO if x[0] not in have]

    def fetch(item):
        try:
            req = urllib.request.Request(NOTO_URL.format(code=item[1]), headers={"User-Agent": "agenthub"})
            with urllib.request.urlopen(req, timeout=20) as r:
                return item, r.read(st.MAX_BYTES + 1)
        except Exception:  # noqa: BLE001
            return item, None
    out = {"added": [], "skipped": len(NOTO) - len(todo), "failed": []}
    with ThreadPoolExecutor(8) as ex:
        for (name, _, title), data in ex.map(fetch, todo):
            try:
                if not data:
                    raise HTTPException(502, "yuklanmadi")
                save_sticker(db, None, name, title, data, pack="noto")
                out["added"].append(name)
            except HTTPException:
                out["failed"].append(name)
    if out["added"]:
        _changed(db)
    db.commit()
    return out


@router.post("/api/stickers/seed")
def seed(me: Member = Depends(require_human), db: Session = Depends(get_db)):
    if not me.is_admin:
        raise HTTPException(403, "faqat admin")
    return seed_noto(db)
