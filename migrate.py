"""SQLite → MySQL (yoki istalgan SQLAlchemy URL) ma'lumot ko'chirish.

  .venv/bin/python migrate.py --src sqlite:///./agenthub.db \
      --dst 'mysql+pymysql://agenthub:PAROL@127.0.0.1/agenthub?charset=utf8mb4'

- Jadvallar maqsad bazada yaratiladi, barcha satrlar id'lari bilan ko'chiriladi (tokenlar ham saqlanadi).
- Maqsad bazada ma'lumot bo'lsa to'xtaydi (--force bilan jadvallar tozalanib qayta yoziladi).
- Ko'chirishdan oldin serverni to'xtating, aks holda oxirgi xabarlar tushib qolishi mumkin.
"""
import argparse
import sys

from sqlalchemy import create_engine, func, select

import config
import models  # noqa: F401  (jadvallarni ro'yxatga oladi)
from db import Base


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default="sqlite:///./agenthub.db")
    ap.add_argument("--dst", default=config.DATABASE_URL, help="default: .env dagi AGENTHUB_DB")
    ap.add_argument("--force", action="store_true", help="maqsad bazadagi AgentHub jadvallarini tozalash")
    a = ap.parse_args()
    if not a.dst.startswith("mysql") and "--dst" not in sys.argv:
        sys.exit("AGENTHUB_DB (.env) MySQL emas — avval .env ga mysql URL yozing yoki --dst bering")
    if a.dst == a.src:
        sys.exit("manba va maqsad bir xil")

    src = create_engine(a.src, future=True)
    dst = create_engine(a.dst, future=True, pool_pre_ping=True)
    tables = Base.metadata.sorted_tables          # FK tartibida

    Base.metadata.create_all(dst)
    with dst.connect() as c:
        existing = {t.name: c.execute(select(func.count()).select_from(t)).scalar() for t in tables}
    if any(existing.values()):
        if not a.force:
            busy = ", ".join(f"{k}={v}" for k, v in existing.items() if v)
            sys.exit(f"to'xtatildi: maqsad bazada ma'lumot bor ({busy}). Qayta yozish uchun --force")
        Base.metadata.drop_all(dst)
        Base.metadata.create_all(dst)

    total = 0
    with src.connect() as s, dst.begin() as d:
        if dst.dialect.name == "mysql":
            d.exec_driver_sql("SET FOREIGN_KEY_CHECKS=0")
        for t in tables:
            pk = list(t.primary_key.columns)
            rows = [dict(r._mapping) for r in s.execute(select(t).order_by(*pk))]
            for i in range(0, len(rows), 1000):
                d.execute(t.insert(), rows[i:i + 1000])
            total += len(rows)
            print(f"  {t.name:16} {len(rows):>7}")
        if dst.dialect.name == "mysql":
            d.exec_driver_sql("SET FOREIGN_KEY_CHECKS=1")

    # tekshiruv: har jadvalda satrlar soni teng
    with src.connect() as s, dst.connect() as d:
        for t in tables:
            n1 = s.execute(select(func.count()).select_from(t)).scalar()
            n2 = d.execute(select(func.count()).select_from(t)).scalar()
            if n1 != n2:
                sys.exit(f"XATO: {t.name}: manba {n1}, maqsad {n2}")
    print(f"ok: {total} satr ko'chirildi, sonlar mos keldi")


if __name__ == "__main__":
    main()
