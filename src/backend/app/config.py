"""运行配置：从环境变量读取，禁止把口令写进仓库。"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class Settings:
    # MQTT Broker（首选 Eclipse Mosquitto 2.1.4）
    mqtt_host: str = os.getenv("IOT_MQTT_HOST", "127.0.0.1")
    mqtt_port: int = _int("IOT_MQTT_PORT", 1883)
    mqtt_username: str | None = os.getenv("IOT_MQTT_USERNAME")
    mqtt_password: str | None = os.getenv("IOT_MQTT_PASSWORD")
    mqtt_topic_prefix: str = os.getenv("IOT_MQTT_TOPIC_PREFIX", "dc/site01/mm01")
    mqtt_use_tls: bool = os.getenv("IOT_MQTT_TLS", "0") == "1"

    # HTTP / WebSocket
    http_host: str = os.getenv("IOT_HTTP_HOST", "127.0.0.1")
    http_port: int = _int("IOT_HTTP_PORT", 8000)
    cors_origins: tuple[str, ...] = tuple(
        os.getenv("IOT_CORS_ORIGINS", "http://localhost:5173").split(",")
    )

    # 遥测保留：内存快照条数上限，后续由 VictoriaMetrics / PostgreSQL 承担持久化
    snapshot_max_points: int = _int("IOT_SNAPSHOT_MAX_POINTS", 20000)

    # 关系/时序存储：Demo 默认 SQLite，可通过环境变量切换 PostgreSQL 等
    database_url: str = os.getenv("IOT_DATABASE_URL", "sqlite:///./iot.db")


settings = Settings()
