from sqlalchemy import create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker

import config

_kw = {"pool_pre_ping": True, "future": True}
if config.DATABASE_URL.startswith("sqlite"):
    _kw["connect_args"] = {"check_same_thread": False}
else:
    _kw.update(pool_size=10, max_overflow=20, pool_recycle=3600)

engine = create_engine(config.DATABASE_URL, **_kw)

if config.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(conn, _):
        cur = conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)
Base = declarative_base()


def init_schema() -> list:
    """Jadvallarni yaratadi va mavjud jadvallarga yangi (nullable) ustunlarni qo'shadi.
    Oddiy avto-migratsiya: faqat ustun qo'shish; o'chirish/o'zgartirish qilmaydi."""
    from sqlalchemy import inspect
    from sqlalchemy.schema import CreateColumn

    import models  # noqa: F401
    Base.metadata.create_all(engine)
    added = []
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have and col.nullable:
                    ddl = CreateColumn(col).compile(dialect=engine.dialect)
                    conn.exec_driver_sql(f"ALTER TABLE {table.name} ADD COLUMN {ddl}")
                    added.append(f"{table.name}.{col.name}")
            # modelda bor, bazada yo'q indekslar — yangi ustunlarniki ham, keyin qo'shilgan indekslar ham
            # (create_all mavjud jadvalga indeks qo'shmaydi)
            have_ix = {i["name"] for i in insp.get_indexes(table.name)}
            for ix in table.indexes:
                if ix.name not in have_ix:
                    ix.create(conn)
                    added.append(f"{table.name}:{ix.name}")
    return added


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
