import uuid

from sqlalchemy import String, create_engine, event, types
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings

IS_SQLITE = settings.database_url.startswith("sqlite")
# `timeout` makes a blocked writer wait for the lock instead of raising
# "database is locked" the moment two staff save at the same time.
connect_args = {"check_same_thread": False, "timeout": 15} if IS_SQLITE else {}
engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

if IS_SQLITE:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _record):
        """WAL lets readers run while one writer commits. Without it the default
        rollback journal serialises the whole file, so a doctor loading a list
        can fail a receptionist's save. No-op on Postgres."""
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=15000")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

# NOTE: SQLite still allows only one writer at a time, and a transaction that
# starts by reading gets SQLITE_BUSY immediately when it later upgrades to a
# write (busy_timeout does not cover that upgrade). Under many simultaneous
# saves some requests will therefore fail on SQLite. Run PostgreSQL — which the
# deployment target already is — for real multi-user write concurrency.


class GUID(types.TypeDecorator):
    """Portable UUID: native UUID on Postgres, CHAR(36) on SQLite."""

    impl = String(36)
    cache_ok = True

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from sqlalchemy.dialects.postgresql import UUID as PGUUID

            return dialect.type_descriptor(PGUUID(as_uuid=True))
        return dialect.type_descriptor(String(36))

    def process_bind_param(self, value, dialect):
        if value is None:
            return value
        if dialect.name == "postgresql":
            return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))
        return str(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return value
        return str(value)


def gen_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


def dev_auto_migrate() -> None:
    """SQLite-only, additive-column dev convenience — NOT a real migration tool.

    Before Alembic is wired up, this adds any new SQLAlchemy model columns that
    are missing from the existing SQLite tables, so local dev doesn't need a DB
    wipe every time a model gains a field. Safe because it only ever adds
    columns, never drops/alters existing ones. No-op on Postgres.
    """
    if not settings.database_url.startswith("sqlite"):
        return
    from sqlalchemy import inspect, text

    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in inspector.get_table_names():
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for col in table.columns:
                if col.name in existing:
                    continue
                col_type = col.type.compile(dialect=engine.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{col.name}" {col_type}'))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
