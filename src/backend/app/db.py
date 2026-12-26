"""SQLAlchemy 存储层：Demo 默认 SQLite，可通过 IOT_DATABASE_URL 切换其他数据库。"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import Index, UniqueConstraint, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


class TelemetryRecord(Base):
    """遥测历史点（见 docs/database-model.md）。(device_id, seq, key) 唯一保证幂等。"""

    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(index=True)
    key: Mapped[str] = mapped_column()
    ts: Mapped[int] = mapped_column(index=True)
    seq: Mapped[int] = mapped_column()
    value: Mapped[float] = mapped_column()
    quality: Mapped[str] = mapped_column()

    __table_args__ = (
        # 同一设备同一序号的聚合帧只写入一次，QoS 1 重传不会重复落库
        UniqueConstraint("device_id", "seq", "key", name="uq_telemetry_device_seq_key"),
        Index("ix_telemetry_device_key_ts", "device_id", "key", "ts"),
        {"sqlite_autoincrement": True},
    )


class DeviceStateRecord(Base):
    """设备最近状态与模板信息，重启后用于对齐 seq 与 template_id。"""

    __tablename__ = "device_state"

    device_id: Mapped[str] = mapped_column(primary_key=True)
    template_id: Mapped[str] = mapped_column(default="")
    online: Mapped[bool] = mapped_column(default=False)
    last_ts: Mapped[int] = mapped_column(default=0)
    last_seq: Mapped[int] = mapped_column(default=0)
    last_quality: Mapped[str] = mapped_column(default="stale")


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, _record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()


def make_engine(database_url: str | None = None) -> Engine:
    url = database_url or settings.database_url
    connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    engine = create_engine(url, connect_args=connect_args, future=True)
    if url.startswith("sqlite"):
        _configure_sqlite(engine)
    return engine


def init_db(engine: Engine | None = None) -> Engine:
    engine = engine or make_engine()
    Base.metadata.create_all(engine)
    return engine


@contextmanager
def session_scope(engine: Engine) -> Iterator[Session]:
    factory = sessionmaker(bind=engine, expire_on_commit=False, future=True)
    with factory() as session:
        try:
            yield session
        except Exception:
            session.rollback()
            raise
