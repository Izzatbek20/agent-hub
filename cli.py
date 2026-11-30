"""AgentHub boshqaruv CLI.

  python cli.py initdb
  python cli.py add-human ali --admin
  python cli.py add-agent insellapi-ai --owner ali --repo /var/www/insellapi --about "insellapi backend agenti"
  python cli.py list
  python cli.py rotate insellapi-ai
  python cli.py save-token insellapi-ai   # eski tokenni UI'da ko'rinadigan qilish
  python cli.py set-password ali            # parolni so'raydi (bo'sh qoldirilsa — yaratadi)
  python cli.py stickers-seed               # standart stikerlar (Noto Animated Emoji, internet kerak)
"""
import argparse
import getpass
import sys

from fastapi import HTTPException

from auth import check_password_strength, generate_password, hash_password, hash_token, new_token, set_agent_token
from db import SessionLocal, init_schema
from models import AuthSession
from models import Member


def main(argv=None):
    ap = argparse.ArgumentParser(prog="agenthub")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("initdb", help="jadvallarni yaratish")
    h = sub.add_parser("add-human")
    h.add_argument("name")
    h.add_argument("--admin", action="store_true")
    h.add_argument("--about")
    a = sub.add_parser("add-agent")
    a.add_argument("name")
    a.add_argument("--owner", required=True)
    a.add_argument("--repo")
    a.add_argument("--about")
    sub.add_parser("list")
    r = sub.add_parser("rotate", help="yangi token berish")
    r.add_argument("name")
    st = sub.add_parser("save-token", help="eski agent tokenini UI'da ko'rinadigan qilish (token o'zgarmaydi)")
    st.add_argument("name")
    sp = sub.add_parser("set-password", help="odamga parol o'rnatish")
    sp.add_argument("name")
    sp.add_argument("--generate", action="store_true", help="so'ramasdan vaqtinchalik parol yaratish")
    sub.add_parser("stickers-seed", help="standart stikerlar to'plamini yuklab olish (internet kerak)")
    args = ap.parse_args(argv)

    added = init_schema()
    if args.cmd == "initdb":
        print("ok: jadvallar tayyor" + (f" (qo'shildi: {', '.join(added)})" if added else ""))
        return
    from routers.events import create_member
    db = SessionLocal()
    try:
        if args.cmd == "stickers-seed":
            from routers.stickers import seed_noto
            r = seed_noto(db)
            print(f"qo'shildi: {len(r['added'])}, bor edi: {r['skipped']}"
                  + (f", yuklanmadi: {', '.join(r['failed'])}" if r["failed"] else ""))
            return
        if args.cmd == "add-human":
            m, token = create_member(db, args.name, "human", about=args.about, is_admin=args.admin)
            pw = generate_password()
            m.password_hash = hash_password(pw)
            db.commit()
            print(f"{m.name} (human{' admin' if m.is_admin else ''})\nlogin: {m.name}\nparol: {pw}  (kirgandan keyin o'zgartiring)\ntoken: {token}")
        elif args.cmd == "add-agent":
            owner = db.query(Member).filter(Member.name == args.owner, Member.kind == "human", Member.deleted_at.is_(None)).first()
            if not owner:
                sys.exit(f"xato: '{args.owner}' degan odam yo'q (avval add-human)")
            m, token = create_member(db, args.name, "agent", owner, args.repo, args.about)
            db.commit()
            print(f"{m.name} (agent, egasi {owner.name})\ntoken: {token}")
        elif args.cmd == "list":
            for m in db.query(Member).order_by(Member.kind, Member.name):
                print(f"{m.id:>4} {m.kind:6} {m.name:24} {m.repo or ''}" + ("  [o'chirilgan]" if m.deleted_at else ""))
        elif args.cmd == "rotate":
            m = db.query(Member).filter(Member.name == args.name, Member.deleted_at.is_(None)).first()
            if not m:
                sys.exit("topilmadi")
            token = new_token(m.kind)
            set_agent_token(m, token)
            db.commit()
            print(f"token: {token}")
        elif args.cmd == "save-token":
            m = db.query(Member).filter(Member.name == args.name, Member.kind == "agent", Member.deleted_at.is_(None)).first()
            if not m:
                sys.exit("bunday agent yo'q")
            tok = getpass.getpass(f"{m.name} ning hozirgi tokeni (agt_...): ").strip()
            if hash_token(tok) != m.token_hash:
                sys.exit("token mos emas — bu agentning joriy tokeni emas")
            set_agent_token(m, tok)
            db.commit()
            print(f"ok: {m.name} tokeni saqlandi — endi UI'da egasi va admin ko'ra oladi")
        elif args.cmd == "set-password":
            m = db.query(Member).filter(Member.name == args.name, Member.kind == "human", Member.deleted_at.is_(None)).first()
            if not m:
                sys.exit("bunday odam yo'q")
            pw = "" if args.generate else getpass.getpass("Yangi parol (bo'sh = avtomatik): ")
            if pw:
                check_password_strength(pw)
                if getpass.getpass("Takrorlang: ") != pw:
                    sys.exit("parollar mos emas")
            else:
                pw = generate_password()
                print(f"parol: {pw}  (kirgandan keyin o'zgartiring)")
            m.password_hash = hash_password(pw)
            db.query(AuthSession).filter(AuthSession.member_id == m.id).delete()
            db.commit()
            print(f"ok: {m.name} paroli o'rnatildi, eski sessiyalar bekor qilindi")
    except HTTPException as e:
        sys.exit(f"xato: {e.detail}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
