"""消息契约：与采集服务 src/collector/src/mqtt_publisher.c 的 JSON 字段保持一致。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Quality = Literal["good", "bad", "stale"]


class TelemetryMessage(BaseModel):
    """{prefix}/{device_id}/telemetry 的有效载荷。"""

    device_id: str = Field(..., description="全局唯一设备 ID，如 MM01-TH-01")
    ts: int = Field(..., description="毫秒时间戳")
    seq: int = Field(0, description="单调递增序号，用于断线重连后对齐")
    quality: Quality = "good"
    values: dict[str, float] = Field(default_factory=dict)


class DeviceStatus(BaseModel):
    """{prefix}/{device_id}/status 的有效载荷（retained + LWT）。"""

    online: bool


class DeviceSnapshot(BaseModel):
    """对前端暴露的设备实时快照。"""

    device_id: str
    online: bool = False
    ts: int = 0
    quality: Quality = "stale"
    values: dict[str, float] = Field(default_factory=dict)


class AlarmEvent(BaseModel):
    """告警事件（第八章）：越限产生，恢复后闭合。"""

    alarm_id: str
    device_id: str
    key: str
    level: Literal["info", "warning", "critical"] = "warning"
    message: str
    raised_at: int
    cleared_at: int | None = None
