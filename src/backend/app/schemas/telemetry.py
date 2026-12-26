"""消息契约：与 docs/message-contract.md 及采集器 mqtt_publisher.c 保持一致。"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Quality = Literal["good", "bad", "stale"]


class TelemetryMessage(BaseModel):
    """{prefix}/{device_id}/telemetry 的有效载荷（设备级测点聚合帧）。"""

    device_id: str = Field(..., description="全局唯一设备 ID，如 MM01-TH-01")
    template_id: str = Field("", description="参数模板 ID，如 ID1")
    ts: int = Field(..., description="采集时刻毫秒时间戳")
    seq: int = Field(0, description="每设备单调递增序号，用于去重与乱序检测")
    quality: Quality = "good"
    values: dict[str, float] = Field(default_factory=dict)


class DeviceStatus(BaseModel):
    """{prefix}/{device_id}/status 与 {prefix}/service/status（retained + LWT）。"""

    online: bool
    ts: int = 0
    reason: Literal["normal", "lwt", "shutdown"] | None = None


class DeviceSnapshot(BaseModel):
    """对前端暴露的设备实时快照。"""

    device_id: str
    template_id: str = ""
    online: bool = False
    ts: int = 0
    seq: int = 0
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
