"""配置模型与校验：与 configs/points.schema.json 及采集器 point_table.h 对齐。"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,31}$")

DataType = Literal["int16", "uint16", "int32", "uint32", "float32"]
ByteOrder = Literal["AB", "BA", "ABCD", "BADC", "CDAB", "DCBA"]
WORD_COUNT = {"int16": 1, "uint16": 1, "int32": 2, "uint32": 2, "float32": 2}


class PointSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    key: str = Field(..., pattern=KEY_RE.pattern)
    fc: Literal[3, 4] = 3
    addr: int = Field(..., ge=0, le=65535)
    count: int = Field(1, ge=1, le=4)
    type: DataType = "int16"
    byte_order: ByteOrder = "AB"
    scale: float = Field(1.0, gt=0)
    offset: float = 0.0
    unit: str = Field("", max_length=16)
    low: float | None = None
    high: float | None = None

    @model_validator(mode="after")
    def check_consistency(self) -> "PointSchema":
        expected = WORD_COUNT[self.type]
        if self.count != expected:
            raise ValueError(f"type {self.type} requires count={expected}, got {self.count}")
        if self.low is not None and self.high is not None and self.low > self.high:
            raise ValueError("low must be <= high")
        return self


class DeviceSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(..., pattern=ID_RE.pattern)
    template_id: str = Field(..., pattern=ID_RE.pattern)
    host: str = Field("127.0.0.1", max_length=64)
    port: int = Field(502, ge=1, le=65535)
    slave_id: int = Field(1, ge=1, le=247)
    poll_interval_ms: int = Field(2000, ge=100, le=600000)
    timeout_ms: int = Field(1000, ge=50, le=60000)
    retry: int = Field(3, ge=0, le=10)
    points: list[PointSchema] = Field(default_factory=list)
    device_name: str = Field("", max_length=64)
    site: str = Field("site01", max_length=32)
    module_id: str = Field("mm01", max_length=32)
    cabinet_id: str = Field("", max_length=32)
    protocol: Literal["modbus-tcp", "simulator"] = "modbus-tcp"
    enabled: bool = True
    model_binding: str = Field("", max_length=64)

    @field_validator("points")
    @classmethod
    def unique_keys(cls, points: list[PointSchema]) -> list[PointSchema]:
        keys = [p.key for p in points]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate point key in device")
        return points


class PointTableSchema(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int = Field(1, ge=1)
    devices: list[DeviceSchema]

    @field_validator("devices")
    @classmethod
    def unique_devices(cls, devices: list[DeviceSchema]) -> list[DeviceSchema]:
        ids = [d.device_id for d in devices]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate device_id")
        return devices
