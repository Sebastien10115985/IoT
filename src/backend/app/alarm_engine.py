"""告警引擎（阶段 3）：阈值/变化率/通信中断、去抖恢复、抑制与持久化。

实现依据 docs/alarm-state-machine.md。告警评估入口 evaluate(snapshot) 由 MQTT 回调线程调用；
所有状态变更写入 SQLite 并经 WebSocketHub 推送 alarm:new / alarm:resolved。
"""

from __future__ import annotations

import json
import logging
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select

from .db import AlarmEventRecord, session_scope
from .schemas import DeviceSnapshot
from .store import TelemetryStore
from .ws_hub import WebSocketHub

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Rule:
    kind: str                    # threshold / rate_of_change / comm_lost
    key: str = ""                # "*" 表示任意测点
    bound: str | None = None     # threshold 的 low / high
    low: float | None = None
    high: float | None = None
    max_rate_per_s: float | None = None
    level: str = "warning"
    device_id: str | None = None
    template_id: str | None = None


@dataclass
class AlarmConfig:
    debounce_periods: int = 3
    recover_periods: int = 3
    comm_lost_debounce_periods: int = 2
    comm_lost_recover_periods: int = 2
    hysteresis_ratio: float = 0.02
    rules: list[Rule] = field(default_factory=list)

    @classmethod
    def load(cls, rules_path: str | None = None, points_path: str | None = None) -> "AlarmConfig":
        rules_file = Path(rules_path or os.getenv("IOT_ALARM_RULES", str(ROOT / "configs" / "alarm_rules.example.json")))
        points_file = Path(points_path or os.getenv("IOT_POINTS_CONFIG", str(ROOT / "configs" / "points.example.json")))
        cfg = cls()
        if rules_file.exists():
            raw = json.loads(rules_file.read_text(encoding="utf-8"))
            cfg.debounce_periods = max(1, int(raw.get("debounce_periods", 3)))
            cfg.recover_periods = max(1, int(raw.get("recover_periods", 3)))
            cfg.comm_lost_debounce_periods = max(1, int(raw.get("comm_lost_debounce_periods", 2)))
            cfg.comm_lost_recover_periods = max(1, int(raw.get("comm_lost_recover_periods", 2)))
            cfg.hysteresis_ratio = max(0.0, float(raw.get("hysteresis_ratio", 0.02)))
            for item in raw.get("rules", []):
                kind = str(item.get("kind", "threshold"))
                cfg.rules.append(Rule(
                    kind=kind,
                    key=str(item.get("key", "*")),
                    bound=item.get("bound"),
                    low=item.get("low"),
                    high=item.get("high"),
                    max_rate_per_s=item.get("max_rate_per_s"),
                    level=str(item.get("level", "warning")),
                    device_id=item.get("device_id"),
                    template_id=item.get("template_id"),
                ))
        # 从点表提取阈值规则（low/high 存在即启用）
        if points_file.exists():
            points = json.loads(points_file.read_text(encoding="utf-8"))
            for dev in points.get("devices", []):
                template_id = dev.get("template_id", "")
                for pt in dev.get("points", []):
                    key = pt.get("key")
                    if not key:
                        continue
                    for bound in ("low", "high"):
                        if bound in pt and pt[bound] is not None:
                            cfg.rules.append(Rule(
                                kind="threshold", key=key, bound=bound,
                                low=float(pt["low"]) if "low" in pt and pt["low"] is not None else None,
                                high=float(pt["high"]) if "high" in pt and pt["high"] is not None else None,
                                level="warning", template_id=template_id,
                            ))
        return cfg


class AlarmEngine:
    """按去抖/恢复状态机评估告警，活动告警持久化到 SQLite。"""

    def __init__(self, store: TelemetryStore, hub: WebSocketHub, config: AlarmConfig | None = None) -> None:
        self._store = store
        self._hub = hub
        self._config = config or AlarmConfig.load()
        self._active: dict[str, AlarmEventRecord] = {}
        self._counters: dict[str, dict[str, Any]] = {}
        self._restore()

    def _restore(self) -> None:
        with session_scope(self._store.engine) as session:
            rows = session.execute(
                select(AlarmEventRecord).where(AlarmEventRecord.state != "cleared")
            ).scalars().all()
            for row in rows:
                self._active[row.alarm_id] = row
        log.info("restored %d active/silenced alarm(s)", len(self._active))

    def active_alarms(self) -> list[dict[str, Any]]:
        return [self._to_dict(r) for r in self._active.values()]

    def list_alarms(
        self,
        state: str | None = None,
        device_id: str | None = None,
        level: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        stmt = select(AlarmEventRecord).order_by(AlarmEventRecord.raised_at.desc()).limit(max(1, min(2000, limit)))
        if state:
            stmt = stmt.where(AlarmEventRecord.state == state)
        if device_id:
            stmt = stmt.where(AlarmEventRecord.device_id == device_id)
        if level:
            stmt = stmt.where(AlarmEventRecord.level == level)
        with session_scope(self._store.engine) as session:
            rows = session.execute(stmt).scalars().all()
        return [self._to_dict(r) for r in rows]

    def get_alarm(self, alarm_id: str) -> AlarmEventRecord | None:
        with session_scope(self._store.engine) as session:
            return session.get(AlarmEventRecord, alarm_id)

    def ack(self, alarm_id: str, by: str = "operator", note: str | None = None) -> dict[str, Any] | None:
        with session_scope(self._store.engine) as session:
            rec = session.get(AlarmEventRecord, alarm_id)
            if rec is None or rec.state == "cleared":
                return None
            rec.state = "acked"
            rec.ack_at = int(time.time() * 1000)
            rec.ack_by = by
            if note is not None:
                rec.note = note
            session.commit()
            result = self._to_dict(rec)
        if alarm_id in self._active:
            self._active[alarm_id].state = "acked"
        return result

    def silence(self, alarm_id: str, duration_s: int = 300, note: str | None = None) -> dict[str, Any] | None:
        with session_scope(self._store.engine) as session:
            rec = session.get(AlarmEventRecord, alarm_id)
            if rec is None or rec.state == "cleared":
                return None
            rec.state = "silenced"
            rec.silenced_until = int(time.time() * 1000) + max(1, duration_s) * 1000
            if note is not None:
                rec.note = note
            session.commit()
            result = self._to_dict(rec)
        if alarm_id in self._active:
            self._active[alarm_id].state = "silenced"
        return result

    def add_note(self, alarm_id: str, note: str) -> dict[str, Any] | None:
        with session_scope(self._store.engine) as session:
            rec = session.get(AlarmEventRecord, alarm_id)
            if rec is None:
                return None
            rec.note = note
            session.commit()
            return self._to_dict(rec)

    # -- 评估 ---------------------------------------------------------------
    def evaluate(self, snapshot: DeviceSnapshot, now_ms: int | None = None) -> None:
        now = now_ms if now_ms is not None else int(time.time() * 1000)
        rules = self._rules_for(snapshot)
        offline = (not snapshot.online) or snapshot.quality in ("bad", "stale")

        # 通信中断：上游异常时抑制下属测点的次生告警
        for rule in rules:
            if rule.kind == "comm_lost":
                self._update(
                    alarm_id=f"{snapshot.device_id}:comm_lost",
                    device_id=snapshot.device_id,
                    triggered=offline,
                    rule=rule,
                    trigger_value=None,
                    threshold=None,
                    message=f"{snapshot.device_id} 通信中断（quality={snapshot.quality}）",
                    debounce=self._config.comm_lost_debounce_periods,
                    recover=self._config.comm_lost_recover_periods,
                    now=now,
                )
        if offline:
            return

        for rule in rules:
            if rule.kind == "comm_lost":
                continue
            if rule.kind == "threshold":
                key = rule.key
                if key not in snapshot.values:
                    continue
                value = snapshot.values[key]
                triggered, threshold, message = self._threshold_state(rule, value)
                self._update(
                    alarm_id=f"{snapshot.device_id}:{key}:{rule.bound}",
                    device_id=snapshot.device_id,
                    triggered=triggered,
                    rule=rule,
                    trigger_value=value,
                    threshold=threshold,
                    message=message,
                    debounce=self._config.debounce_periods,
                    recover=self._config.recover_periods,
                    now=now,
                )
            elif rule.kind == "rate_of_change":
                key = rule.key
                if key not in snapshot.values or rule.max_rate_per_s is None:
                    continue
                value = snapshot.values[key]
                counter = self._counters.setdefault(f"{snapshot.device_id}:{key}:rate",
                                                    {"trigger": 0, "normal": 0, "prev_value": None, "prev_ts": 0})
                prev_value = counter.get("prev_value")
                prev_ts = counter.get("prev_ts", 0)
                counter["prev_value"] = value
                counter["prev_ts"] = snapshot.ts or now
                if prev_value is None or not snapshot.ts or snapshot.ts <= prev_ts:
                    continue
                rate = abs(value - prev_value) / ((snapshot.ts - prev_ts) / 1000.0)
                triggered = rate > rule.max_rate_per_s
                self._update(
                    alarm_id=f"{snapshot.device_id}:{key}:rate",
                    device_id=snapshot.device_id,
                    triggered=triggered,
                    rule=rule,
                    trigger_value=rate,
                    threshold=rule.max_rate_per_s,
                    message=f"{snapshot.device_id}/{key} 变化率 {rate:.3f} 超过 {rule.max_rate_per_s}",
                    debounce=self._config.debounce_periods,
                    recover=self._config.recover_periods,
                    now=now,
                )

    def _rules_for(self, snapshot: DeviceSnapshot) -> list[Rule]:
        merged: dict[str, Rule] = {}
        for rule in self._config.rules:
            if rule.device_id not in (None, snapshot.device_id):
                continue
            if rule.template_id not in (None, snapshot.template_id):
                continue
            if rule.kind == "comm_lost":
                merged.setdefault("comm_lost", rule)
                continue
            if rule.key in (None, "", "*"):
                continue
            alarm_id = f"{snapshot.device_id}:{rule.key}:{rule.kind}:{rule.bound or ''}"
            # 显式规则优先于点表规则
            if rule.device_id or rule.template_id or alarm_id not in merged:
                if rule.kind == "threshold" and (rule.low is None and rule.high is None):
                    base = merged.get(alarm_id)
                    if base:
                        merged[alarm_id] = Rule(
                            kind="threshold", key=rule.key, bound=rule.bound,
                            low=rule.low if rule.bound == "low" else base.low,
                            high=rule.high if rule.bound == "high" else base.high,
                            level=rule.level, device_id=rule.device_id, template_id=rule.template_id,
                        )
                    continue
                merged[alarm_id] = rule
        merged.setdefault("comm_lost", Rule(kind="comm_lost", level="critical"))
        return list(merged.values())

    def _threshold_state(self, rule: Rule, value: float) -> tuple[bool, float | None, str]:
        low, high = rule.low, rule.high
        span = max(abs(low or 0.0), abs(high or 0.0), 1.0)
        deadband = span * self._config.hysteresis_ratio
        if rule.bound == "low" and low is not None:
            normal = value >= low + deadband
            return (not normal, low, f"{rule.key} {value:.2f} 低于下限 {low}")
        if rule.bound == "high" and high is not None:
            triggered = value > high
            normal = value <= high - deadband
            return (not normal, high, f"{rule.key} {value:.2f} 超过上限 {high}")
        if low is not None and high is not None:
            triggered = value < low or value > high
            normal = (low + deadband) <= value <= (high - deadband)
            return (not normal, low if value < low else high, f"{rule.key} {value:.2f} 越限 [{low}, {high}]")
        return False, None, ""

    def _update(
        self,
        alarm_id: str,
        device_id: str,
        triggered: bool,
        rule: Rule,
        trigger_value: float | None,
        threshold: float | None,
        message: str,
        debounce: int,
        recover: int,
        now: int,
    ) -> None:
        counter = self._counters.setdefault(alarm_id, {"trigger": 0, "normal": 0})
        active = self._active.get(alarm_id)

        if triggered:
            counter["trigger"] += 1
            counter["normal"] = 0
            if active is not None:
                # 重复告警抑制：活动/已确认/已静默期间不重复入库与推送
                if active.trigger_value != trigger_value or active.message != message:
                    with session_scope(self._store.engine) as session:
                        rec = session.get(AlarmEventRecord, alarm_id)
                        if rec:
                            rec.trigger_value = trigger_value
                            rec.message = message
                            rec.last_seen_at = now
                            session.commit()
                            self._active[alarm_id] = rec
                return
            if counter["trigger"] < debounce:
                return
            with session_scope(self._store.engine) as session:
                rec = AlarmEventRecord(
                    alarm_id=alarm_id, device_id=device_id, key=rule.key,
                    rule_kind=rule.kind, level=rule.level, state="active",
                    trigger_value=trigger_value, threshold=threshold, message=message,
                    raised_at=now, cleared_at=None, last_seen_at=now,
                )
                session.add(rec)
                session.commit()
            self._active[alarm_id] = rec
            self._hub.queue_direct({"type": "alarm:new", **self._to_dict(rec)})
            return

        counter["normal"] += 1
        counter["trigger"] = 0
        if active is None or counter["normal"] < recover:
            return
        with session_scope(self._store.engine) as session:
            rec = session.get(AlarmEventRecord, alarm_id)
            if rec is None:
                return
            rec.state = "cleared"
            rec.cleared_at = now
            rec.last_seen_at = now
            session.commit()
        self._active.pop(alarm_id, None)
        self._hub.queue_direct({"type": "alarm:resolved", **self._to_dict(rec)})

    @staticmethod
    def _to_dict(rec: AlarmEventRecord) -> dict[str, Any]:
        return {
            "alarm_id": rec.alarm_id,
            "device_id": rec.device_id,
            "key": rec.key,
            "rule_kind": rec.rule_kind,
            "level": rec.level,
            "state": rec.state,
            "trigger_value": rec.trigger_value,
            "threshold": rec.threshold,
            "message": rec.message,
            "raised_at": rec.raised_at,
            "cleared_at": rec.cleared_at,
            "last_seen_at": rec.last_seen_at,
            "ack_at": rec.ack_at,
            "ack_by": rec.ack_by,
            "silenced_until": rec.silenced_until,
            "note": rec.note,
        }
