"""遥测持久化与 (device_id, seq) 幂等/乱序处理（阶段 2）。"""

from __future__ import annotations

import logging
import threading
from typing import Any

from sqlalchemy import Integer, cast, func, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from .db import DeviceStateRecord, TelemetryRecord, session_scope
from .schemas import DeviceSnapshot, TelemetryMessage

log = logging.getLogger(__name__)

MAX_HISTORY_LIMIT = 10000


class TelemetryStore:
    """内存快照 + SQLite/SQLAlchemy 持久化，严格按每设备单调 seq 去重。"""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self._lock = threading.RLock()
        self._snapshots: dict[str, DeviceSnapshot] = {}
        self._last_seq: dict[str, int] = {}
        self._templates: dict[str, str] = {}
        self.duplicate_count = 0
        self.out_of_order_count = 0
        self.gap_count = 0
        self._restore()

    def _restore(self) -> None:
        with session_scope(self.engine) as session:
            for row in session.execute(select(DeviceStateRecord)).scalars():
                self._last_seq[row.device_id] = row.last_seq
                self._templates[row.device_id] = row.template_id
                self._snapshots[row.device_id] = DeviceSnapshot(
                    device_id=row.device_id,
                    template_id=row.template_id,
                    online=row.online,
                    ts=row.last_ts,
                    seq=row.last_seq,
                    quality=row.last_quality,  # type: ignore[arg-type]
                    values={},
                )
        log.info("restored %d device state(s) from storage", len(self._snapshots))

    def snapshots(self) -> list[DeviceSnapshot]:
        with self._lock:
            return [s.model_copy(deep=True) for s in self._snapshots.values()]

    def get(self, device_id: str) -> DeviceSnapshot | None:
        with self._lock:
            snapshot = self._snapshots.get(device_id)
            return snapshot.model_copy(deep=True) if snapshot else None

    def accept(self, msg: TelemetryMessage) -> DeviceSnapshot | None:
        """处理一帧设备级聚合遥测；重复/乱序帧返回 None。"""
        with self._lock:
            current = self._snapshots.get(msg.device_id) or DeviceSnapshot(device_id=msg.device_id)
            last_seq = self._last_seq.get(msg.device_id, 0)

            if msg.seq > 0:
                if msg.seq <= last_seq:
                    # 采集器进程重启后 seq 从 1 重新计数，但时间戳随时钟前进。
                    # 若 seq 回退/持平而 ts 更新，判定为采集器重启并重置水位，
                    # 否则按 QoS 1 重传重复帧或乱序旧帧丢弃。
                    if current.ts and msg.ts > current.ts:
                        log.warning(
                            "collector restart detected for %s: seq %d -> %d, reset watermark",
                            msg.device_id, last_seq, msg.seq,
                        )
                    elif msg.seq == last_seq:
                        self.duplicate_count += 1
                        return None
                    else:
                        self.out_of_order_count += 1
                        return None
                elif last_seq > 0 and msg.seq > last_seq + 1:
                    self.gap_count += 1
                    log.warning("seq gap for %s: %d -> %d", msg.device_id, last_seq, msg.seq)
            elif current.ts and msg.ts < current.ts:
                self.out_of_order_count += 1
                return None

            current.ts = msg.ts
            current.quality = msg.quality
            current.online = True
            current.values.update(msg.values)
            if msg.seq > 0:
                current.seq = msg.seq
                self._last_seq[msg.device_id] = msg.seq
            if msg.template_id:
                current.template_id = msg.template_id
            if msg.template_id:
                self._templates[msg.device_id] = msg.template_id

            try:
                with session_scope(self.engine) as session:
                    if msg.values:
                        session.add_all([
                            TelemetryRecord(
                                device_id=msg.device_id,
                                key=key,
                                ts=msg.ts,
                                seq=msg.seq,
                                value=value,
                                quality=msg.quality,
                            )
                            for key, value in msg.values.items()
                        ])
                    session.merge(
                        DeviceStateRecord(
                            device_id=msg.device_id,
                            template_id=msg.template_id or "",
                            online=True,
                            last_ts=msg.ts,
                            last_seq=self._last_seq.get(msg.device_id, last_seq),
                            last_quality=msg.quality,
                        )
                    )
                    session.commit()
            except IntegrityError:
                # 并发/重启边界下的唯一约束兜底：视为重复帧
                self.duplicate_count += 1
                return None
            self._snapshots[msg.device_id] = current
            return current.model_copy(deep=True)

    def update_status(self, device_id: str, online: bool, ts: int = 0, reason: str | None = None) -> DeviceSnapshot:
        with self._lock:
            current = self._snapshots.get(device_id) or DeviceSnapshot(device_id=device_id)
            current.online = online
            if not online:
                current.quality = "stale"
            if ts:
                current.ts = max(current.ts, ts)
            with session_scope(self.engine) as session:
                session.merge(
                    DeviceStateRecord(
                        device_id=device_id,
                        template_id=self._templates.get(device_id, ""),
                        online=online,
                        last_ts=current.ts,
                        last_seq=self._last_seq.get(device_id, 0),
                        last_quality=current.quality,
                    )
                )
                session.commit()
            self._snapshots[device_id] = current
            return current.model_copy(deep=True)

    def mark_service_offline(self, reason: str = "lwt") -> list[DeviceSnapshot]:
        """采集进程 LWT 离线：该进程下所有设备标记离线，避免误判为在线。"""
        changed: list[DeviceSnapshot] = []
        with self._lock:
            for device_id, snapshot in self._snapshots.items():
                if snapshot.online:
                    changed.append(self.update_status(device_id, False, reason=reason))
        return changed

    def history(
        self,
        device_id: str,
        key: str | None = None,
        start: int | None = None,
        end: int | None = None,
        limit: int = 1000,
        bucket_ms: int | None = None,
    ) -> dict[str, Any]:
        """查询历史遥测；bucket_ms 非空时按时间窗口降采样（avg/min/max/count）。"""
        limit = max(1, min(MAX_HISTORY_LIMIT, limit))
        stmt = select(TelemetryRecord).where(TelemetryRecord.device_id == device_id)
        if key:
            stmt = stmt.where(TelemetryRecord.key == key)
        if start is not None:
            stmt = stmt.where(TelemetryRecord.ts >= start)
        if end is not None:
            stmt = stmt.where(TelemetryRecord.ts <= end)

        if bucket_ms is not None and bucket_ms > 0:
            bucket = cast(TelemetryRecord.ts / bucket_ms, Integer).label("bucket")
            stmt = (
                select(
                    bucket,
                    func.avg(TelemetryRecord.value).label("avg"),
                    func.min(TelemetryRecord.value).label("min"),
                    func.max(TelemetryRecord.value).label("max"),
                    func.count(TelemetryRecord.id).label("count"),
                )
                .where(TelemetryRecord.device_id == device_id)
            )
            if key:
                stmt = stmt.where(TelemetryRecord.key == key)
            if start is not None:
                stmt = stmt.where(TelemetryRecord.ts >= start)
            if end is not None:
                stmt = stmt.where(TelemetryRecord.ts <= end)
            stmt = stmt.group_by(bucket).order_by(bucket).limit(limit)
            with session_scope(self.engine) as session:
                rows = session.execute(stmt).all()
            points = [
                {
                    "ts": int(row.bucket) * bucket_ms,
                    "avg": float(row.avg),
                    "min": float(row.min),
                    "max": float(row.max),
                    "count": int(row.count),
                }
                for row in rows
            ]
            return {"device_id": device_id, "key": key, "bucket_ms": bucket_ms, "points": points}

        stmt = stmt.order_by(TelemetryRecord.ts.asc(), TelemetryRecord.id.asc()).limit(limit)
        with session_scope(self.engine) as session:
            rows = session.execute(stmt).scalars().all()
        points = [
            {"ts": r.ts, "key": r.key, "value": r.value, "quality": r.quality}
            for r in rows
        ]
        return {"device_id": device_id, "key": key, "bucket_ms": None, "points": points}
