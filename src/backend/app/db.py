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
    """遥测历史点（见 docs/database-model.md）。(device_id, key, ts) 唯一保证幂等。

    seq 为采集器进程内自增序号，重启后归零复用，不能作为跨重启的持久唯一键；
    ts 由采集时钟打点单调前进，QoS 1 重传同 ts 仍只落库一次。
    """

    __tablename__ = "telemetry"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(index=True)
    key: Mapped[str] = mapped_column()
    ts: Mapped[int] = mapped_column(index=True)
    seq: Mapped[int] = mapped_column()
    value: Mapped[float] = mapped_column()
    quality: Mapped[str] = mapped_column()

    __table_args__ = (
        # 同一设备同一测点同一时间戳只写入一次；采集器重启 seq 归零也不冲突
        UniqueConstraint("device_id", "key", "ts", name="uq_telemetry_device_key_ts"),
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


class AlarmEventRecord(Base):
    """告警记录（见 docs/alarm-state-machine.md），活动告警重启后需保留。"""

    __tablename__ = "alarm_events"

    alarm_id: Mapped[str] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(index=True)
    key: Mapped[str] = mapped_column(default="")
    rule_kind: Mapped[str] = mapped_column(default="threshold")
    level: Mapped[str] = mapped_column(default="warning")
    state: Mapped[str] = mapped_column(default="active", index=True)
    trigger_value: Mapped[float | None] = mapped_column(default=None)
    threshold: Mapped[float | None] = mapped_column(default=None)
    message: Mapped[str] = mapped_column(default="")
    raised_at: Mapped[int] = mapped_column(default=0)
    cleared_at: Mapped[int | None] = mapped_column(default=None)
    last_seen_at: Mapped[int] = mapped_column(default=0)
    ack_at: Mapped[int | None] = mapped_column(default=None)
    ack_by: Mapped[str | None] = mapped_column(default=None)
    silenced_until: Mapped[int | None] = mapped_column(default=None)
    note: Mapped[str | None] = mapped_column(default=None)

    __table_args__ = (Index("ix_alarm_device_state", "device_id", "state"),)


class ParamTemplateRecord(Base):
    """参数模板（见 docs/database-model.md）。"""

    __tablename__ = "param_templates"

    template_id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(default="")
    description: Mapped[str] = mapped_column(default="")


class PointRecord(Base):
    """测点定义；与采集器 JSON Schema 一一对应。"""

    __tablename__ = "points"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    template_id: Mapped[str] = mapped_column(index=True)
    key: Mapped[str] = mapped_column()
    fc: Mapped[int] = mapped_column(default=3)
    addr: Mapped[int] = mapped_column(default=0)
    count: Mapped[int] = mapped_column(default=1)
    type: Mapped[str] = mapped_column(default="int16")
    byte_order: Mapped[str] = mapped_column(default="AB")
    scale: Mapped[float] = mapped_column(default=1.0)
    offset: Mapped[float] = mapped_column(default=0.0)
    unit: Mapped[str] = mapped_column(default="")
    low: Mapped[float | None] = mapped_column(default=None)
    high: Mapped[float | None] = mapped_column(default=None)

    __table_args__ = (UniqueConstraint("template_id", "key", name="uq_point_template_key"),)


class DeviceConfigRecord(Base):
    """设备实例配置；所属模板与采集器点表一致。"""

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(primary_key=True)
    device_name: Mapped[str] = mapped_column(default="")
    site: Mapped[str] = mapped_column(default="site01")
    module_id: Mapped[str] = mapped_column(default="mm01")
    cabinet_id: Mapped[str] = mapped_column(default="")
    template_id: Mapped[str] = mapped_column(index=True)
    protocol: Mapped[str] = mapped_column(default="modbus-tcp")
    host: Mapped[str] = mapped_column(default="127.0.0.1")
    port: Mapped[int] = mapped_column(default=502)
    slave_id: Mapped[int] = mapped_column(default=1)
    poll_interval_ms: Mapped[int] = mapped_column(default=2000)
    timeout_ms: Mapped[int] = mapped_column(default=1000)
    retry: Mapped[int] = mapped_column(default=3)
    enabled: Mapped[bool] = mapped_column(default=True)
    model_binding: Mapped[str] = mapped_column(default="")


class ConfigVersionRecord(Base):
    """版本化配置快照与生效状态。"""

    __tablename__ = "config_versions"

    version: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    created_at: Mapped[int] = mapped_column(default=0)
    applied_at: Mapped[int | None] = mapped_column(default=None)
    checksum: Mapped[str] = mapped_column(default="")
    payload_json: Mapped[str] = mapped_column(default="{}")
    status: Mapped[str] = mapped_column(default="validated")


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


def _migrate_telemetry_unique_key(engine: Engine) -> None:
    """将旧库 telemetry 的 (device_id, seq, key) 唯一约束迁移为 (device_id, key, ts)。

    旧约束在采集器重启 seq 归零后与历史冲突，导致整批遥测落库失败。仅 SQLite 且
    检测到旧约束时执行一次，幂等且保留历史数据。
    """
    if engine.url.get_backend_name() != "sqlite":
        return
    with engine.begin() as conn:
        row = conn.exec_driver_sql(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='telemetry'"
        ).fetchone()
        if not row or "uq_telemetry_device_seq_key" not in (row[0] or ""):
            return
        # (device_id, key, ts) 无重复时才重建；极端重复保留最早一行
        conn.exec_driver_sql(
            'CREATE TABLE telemetry_migrated ('
            'id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, '
            'device_id VARCHAR NOT NULL, '
            '"key" VARCHAR NOT NULL, '
            'ts INTEGER NOT NULL, '
            'seq INTEGER NOT NULL, '
            'value DOUBLE NOT NULL, '
            'quality VARCHAR NOT NULL, '
            'CONSTRAINT uq_telemetry_device_key_ts UNIQUE (device_id, "key", ts))'
        )
        conn.exec_driver_sql(
            'INSERT INTO telemetry_migrated (id, device_id, "key", ts, seq, value, quality) '
            'SELECT id, device_id, "key", ts, seq, value, quality FROM telemetry '
            'GROUP BY device_id, "key", ts'
        )
        conn.exec_driver_sql("DROP TABLE telemetry")
        conn.exec_driver_sql("ALTER TABLE telemetry_migrated RENAME TO telemetry")
        conn.exec_driver_sql("CREATE INDEX ix_telemetry_device_id ON telemetry (device_id)")
        conn.exec_driver_sql("CREATE INDEX ix_telemetry_ts ON telemetry (ts)")
        conn.exec_driver_sql(
            'CREATE INDEX ix_telemetry_device_key_ts ON telemetry (device_id, "key", ts)'
        )


def init_db(engine: Engine | None = None) -> Engine:
    engine = engine or make_engine()
    Base.metadata.create_all(engine)
    _migrate_telemetry_unique_key(engine)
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
