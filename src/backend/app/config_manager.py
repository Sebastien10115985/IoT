"""配置管理（阶段 4）：设备/模板/测点 CRUD、严格校验、版本化导出与安全重载。

非法配置在写入前即被拒绝，不会破坏当前生效配置；导出文件与采集器点表 JSON Schema 一致。
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select

from .db import (
    ConfigVersionRecord,
    DeviceConfigRecord,
    ParamTemplateRecord,
    PointRecord,
    session_scope,
)
from .schemas.config import PointSchema, PointTableSchema

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]

DEVICE_FIELDS = (
    "device_id", "template_id", "host", "port", "slave_id",
    "poll_interval_ms", "timeout_ms", "retry", "device_name",
    "site", "module_id", "cabinet_id", "protocol", "enabled", "model_binding",
)
POINT_FIELDS = (
    "key", "fc", "addr", "count", "type", "byte_order",
    "scale", "offset", "unit", "low", "high",
)


class ConfigValidationError(ValueError):
    """配置校验失败：携带可读的错误列表。"""

    def __init__(self, errors: list[str]) -> None:
        self.errors = errors
        super().__init__("; ".join(errors))


def _canonical(payload: dict[str, Any]) -> str:
    clean = {k: v for k, v in payload.items() if k not in ("config_version", "checksum")}
    return json.dumps(clean, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _checksum(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:16]


class ConfigManager:
    """以数据库为准的配置中心，导出 JSON 供采集器重载。"""

    def __init__(self, engine, active_path: str | None = None) -> None:
        self._engine = engine
        self._active_path = Path(
            active_path or os.getenv("IOT_ACTIVE_POINTS_PATH", str(ROOT / "configs" / "points.active.json"))
        )
        self._templates: dict[str, dict[str, Any]] = {}
        self._devices: dict[str, dict[str, Any]] = {}
        self._effective_version = 0
        self._checksum = ""
        self._reload_result: dict[str, Any] | None = None
        self._load_from_db()
        if not self._devices:
            seed_path = Path(os.getenv("IOT_POINTS_CONFIG", str(ROOT / "configs" / "points.example.json")))
            if seed_path.exists():
                seed = json.loads(seed_path.read_text(encoding="utf-8"))
                self.apply_table(seed)
                log.info("seeded configuration from %s (version=%d)", seed_path, self._effective_version)
        else:
            with session_scope(self._engine) as session:
                latest = session.execute(
                    select(ConfigVersionRecord.version).order_by(ConfigVersionRecord.version.desc()).limit(1)
                ).scalar_one_or_none()
                self._effective_version = int(latest or 0)
            self._checksum = _checksum(self.export_table())

    # -- 读取与导出 ---------------------------------------------------------
    def _load_from_db(self) -> None:
        with session_scope(self._engine) as session:
            templates = {r.template_id: {"template_id": r.template_id, "name": r.name,
                                         "description": r.description, "points": []}
                         for r in session.execute(select(ParamTemplateRecord)).scalars()}
            for r in session.execute(select(PointRecord).order_by(PointRecord.id)).scalars():
                if r.template_id in templates:
                    pt = {k: getattr(r, k) for k in POINT_FIELDS}
                    templates[r.template_id]["points"].append({k: v for k, v in pt.items() if v is not None})
            self._templates = templates
            self._devices = {}
            for r in session.execute(select(DeviceConfigRecord)).scalars():
                dev = {k: getattr(r, k) for k in DEVICE_FIELDS}
                self._devices[r.device_id] = dev

    def export_table(self) -> dict[str, Any]:
        """返回当前生效的点表 JSON（与采集器 Schema 一致）。"""
        devices = []
        for dev in self._devices.values():
            item = copy.deepcopy(dev)
            tpl = self._templates.get(dev["template_id"])
            item["points"] = copy.deepcopy(tpl["points"]) if tpl else []
            devices.append(item)
        payload: dict[str, Any] = {
            "version": 1,
            "config_version": self._effective_version,
            "checksum": self._checksum,
            "devices": devices,
        }
        return payload

    def validate(self, table: dict[str, Any]) -> dict[str, Any]:
        try:
            return PointTableSchema.model_validate(table).model_dump(exclude_unset=False)
        except ValidationError as exc:
            raise ConfigValidationError([f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()]) from exc

    def apply_table(self, table: dict[str, Any], *, keep_orphans: bool = False) -> dict[str, Any]:
        """严格校验后原子写入数据库并生成版本化配置文件。"""
        validated = self.validate(table)
        payload = {"version": 1, "devices": validated["devices"]}
        now = int(time.time() * 1000)
        with session_scope(self._engine) as session:
            session.execute(delete(DeviceConfigRecord))
            session.execute(delete(PointRecord))
            session.execute(delete(ParamTemplateRecord))
            templates: dict[str, dict[str, Any]] = {}
            for dev in validated["devices"]:
                tid = dev["template_id"]
                tpl = templates.setdefault(tid, {"template_id": tid, "name": tid,
                                                 "description": "", "points": []})
                if not tpl["points"]:
                    tpl["points"] = dev["points"]
                session.add(DeviceConfigRecord(**{k: dev.get(k) for k in DEVICE_FIELDS}))
            if keep_orphans:
                for tid, tpl in self._templates.items():
                    if tid not in templates:
                        templates[tid] = tpl
            for tpl in templates.values():
                session.add(ParamTemplateRecord(template_id=tpl["template_id"], name=tpl.get("name", ""),
                                                description=tpl.get("description", "")))
                for pt in tpl["points"]:
                    session.add(PointRecord(template_id=tpl["template_id"],
                                            **{k: pt.get(k) for k in POINT_FIELDS}))
            version = session.execute(
                select(ConfigVersionRecord.version).order_by(ConfigVersionRecord.version.desc()).limit(1)
            ).scalar_one_or_none()
            next_version = int(version or 0) + 1
            session.add(ConfigVersionRecord(
                version=next_version, created_at=now, applied_at=now,
                checksum="", payload_json="{}", status="applied",
            ))
            session.commit()
        self._effective_version = next_version
        self._load_from_db()
        # 用规范化后的生效配置生成版本快照与校验和，保证版本导出与当前配置一致
        canonical = {"version": 1, "devices": self.export_table()["devices"]}
        checksum = _checksum(canonical)
        with session_scope(self._engine) as session:
            row = session.get(ConfigVersionRecord, next_version)
            if row:
                row.checksum = checksum
                row.payload_json = json.dumps(canonical, ensure_ascii=False)
                session.commit()
        self._checksum = checksum
        self._write_active_file()
        log.info("configuration applied: version=%d checksum=%s", next_version, checksum)
        return self.reload_command()

    def _write_active_file(self) -> None:
        self._active_path.parent.mkdir(parents=True, exist_ok=True)
        self._active_path.write_text(
            json.dumps(self.export_table(), ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def reload_command(self) -> dict[str, Any]:
        return {
            "version": self._effective_version,
            "config_path": str(self._active_path),
            "checksum": self._checksum,
        }

    def set_reload_result(self, result: dict[str, Any]) -> None:
        self._reload_result = result
        log.info("collector config reload result: %s", result)

    @property
    def reload_result(self) -> dict[str, Any] | None:
        return self._reload_result

    def versions(self) -> list[dict[str, Any]]:
        with session_scope(self._engine) as session:
            rows = session.execute(
                select(ConfigVersionRecord).order_by(ConfigVersionRecord.version.desc())
            ).scalars().all()
        return [{"version": r.version, "created_at": r.created_at, "applied_at": r.applied_at,
                 "checksum": r.checksum, "status": r.status} for r in rows]

    def get_version(self, version: int) -> dict[str, Any] | None:
        with session_scope(self._engine) as session:
            row = session.get(ConfigVersionRecord, version)
        return json.loads(row.payload_json) if row else None

    def _commit_mutation(self) -> dict[str, Any]:
        """从内存副本重新组装并校验；非法则抛错，旧配置保持不变。"""
        backup_tpl = copy.deepcopy(self._templates)
        backup_dev = copy.deepcopy(self._devices)
        try:
            # 未被设备引用的模板与测点也必须通过严格校验
            errors: list[str] = []
            for tid, tpl in self._templates.items():
                for pt in tpl.get("points", []):
                    try:
                        PointSchema.model_validate(pt)
                    except ValidationError as exc:
                        errors.extend(f"{tid}.{'.'.join(map(str, e['loc']))}: {e['msg']}"
                                      for e in exc.errors())
            if errors:
                raise ConfigValidationError(errors)
            return self.apply_table(self.export_table(), keep_orphans=True)
        except ConfigValidationError:
            self._templates, self._devices = backup_tpl, backup_dev
            raise

    # -- 模板 / 测点 / 设备 CRUD --------------------------------------------
    def upsert_template(self, template_id: str, name: str = "", description: str = "",
                        points: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        tpl = self._templates.get(template_id, {"template_id": template_id, "points": []})
        tpl = {**tpl, "name": name or tpl.get("name", template_id), "description": description}
        if points is not None:
            tpl["points"] = copy.deepcopy(points)
        self._templates[template_id] = tpl
        return self._commit_mutation()

    def delete_template(self, template_id: str) -> dict[str, Any]:
        if template_id not in self._templates:
            raise ConfigValidationError([f"template {template_id} not found"])
        used = [d["device_id"] for d in self._devices.values() if d["template_id"] == template_id]
        if used:
            raise ConfigValidationError([f"template {template_id} is referenced by devices: {', '.join(used)}"])
        del self._templates[template_id]
        return self._commit_mutation()

    def upsert_point(self, template_id: str, point: dict[str, Any]) -> dict[str, Any]:
        tpl = self._templates.get(template_id)
        if tpl is None:
            raise ConfigValidationError([f"template {template_id} not found"])
        points = copy.deepcopy(tpl["points"])
        key = point.get("key")
        idx = next((i for i, p in enumerate(points) if p.get("key") == key), None)
        if idx is None:
            points.append(point)
        else:
            points[idx] = {**points[idx], **point}
        tpl["points"] = points
        self._templates[template_id] = tpl
        return self._commit_mutation()

    def delete_point(self, template_id: str, key: str) -> dict[str, Any]:
        tpl = self._templates.get(template_id)
        if tpl is None:
            raise ConfigValidationError([f"template {template_id} not found"])
        points = [p for p in tpl["points"] if p.get("key") != key]
        if len(points) == len(tpl["points"]):
            raise ConfigValidationError([f"point {key} not found in template {template_id}"])
        tpl["points"] = points
        self._templates[template_id] = tpl
        return self._commit_mutation()

    def upsert_device(self, device: dict[str, Any]) -> dict[str, Any]:
        device_id = device.get("device_id")
        if not device_id:
            raise ConfigValidationError(["device_id is required"])
        tid = device.get("template_id")
        if tid and tid not in self._templates:
            raise ConfigValidationError([f"template {tid} not found"])
        existing = self._devices.get(device_id, {})
        self._devices[device_id] = {**existing, **device}
        return self._commit_mutation()

    def delete_device(self, device_id: str) -> dict[str, Any]:
        if device_id not in self._devices:
            raise ConfigValidationError([f"device {device_id} not found"])
        del self._devices[device_id]
        return self._commit_mutation()
