"""MQTT 订阅：消费采集服务上报的遥测与在线状态。

注意：paho-mqtt 2.x 使用回调 API v2（CallbackAPIVersion.VERSION2），与 1.x 不兼容。
"""

from __future__ import annotations

import json
import logging
import threading
from typing import Callable

import paho.mqtt.client as mqtt

from .config import Settings
from .schemas import DeviceSnapshot, DeviceStatus, TelemetryMessage

log = logging.getLogger(__name__)

SnapshotCallback = Callable[[DeviceSnapshot], None]


class MqttBridge:
    """订阅 {prefix}/+/telemetry 与 {prefix}/+/status，维护内存快照并回调上层。"""

    def __init__(self, settings: Settings, on_snapshot: SnapshotCallback) -> None:
        self._settings = settings
        self._on_snapshot = on_snapshot
        self._snapshots: dict[str, DeviceSnapshot] = {}
        self._lock = threading.Lock()
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="iot-backend",
            protocol=mqtt.MQTTv5,
        )
        if settings.mqtt_username:
            self._client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        self._client.on_connect = self._handle_connect
        self._client.on_message = self._handle_message

    # -- 生命周期 -----------------------------------------------------------
    def start(self) -> None:
        self._client.connect_async(self._settings.mqtt_host, self._settings.mqtt_port, keepalive=30)
        self._client.loop_start()
        log.info("MQTT bridge started: %s:%s", self._settings.mqtt_host, self._settings.mqtt_port)

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def snapshots(self) -> list[DeviceSnapshot]:
        with self._lock:
            return list(self._snapshots.values())

    def get(self, device_id: str) -> DeviceSnapshot | None:
        with self._lock:
            return self._snapshots.get(device_id)

    # -- paho 回调 ----------------------------------------------------------
    def _handle_connect(self, client, userdata, flags, reason_code, properties) -> None:
        prefix = self._settings.mqtt_topic_prefix
        client.subscribe(f"{prefix}/+/telemetry", qos=1)
        client.subscribe(f"{prefix}/+/status", qos=1)
        log.info("MQTT subscribed: %s (+/telemetry, +/status), rc=%s", prefix, reason_code)

    def _handle_message(self, client, userdata, msg) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            if msg.topic.endswith("/telemetry"):
                data = TelemetryMessage.model_validate(payload)
                snapshot = self._merge(data)
            elif msg.topic.endswith("/status"):
                snapshot = self._merge_status(msg.topic, DeviceStatus.model_validate(payload))
            else:
                return
        except Exception as exc:  # 非法报文只记录，不中断订阅循环
            log.warning("drop invalid message on %s: %s", msg.topic, exc)
            return
        if snapshot is not None:
            self._on_snapshot(snapshot)

    def _merge(self, data: TelemetryMessage) -> DeviceSnapshot:
        with self._lock:
            current = self._snapshots.get(data.device_id) or DeviceSnapshot(device_id=data.device_id)
            # 断线重连后可能出现旧序号，丢弃乱序报文
            if data.seq and current.ts and data.ts < current.ts:
                return current
            current.ts = data.ts
            current.quality = data.quality
            current.online = True
            current.values.update(data.values)
            self._snapshots[data.device_id] = current
            return current

    def _merge_status(self, topic: str, status: DeviceStatus) -> DeviceSnapshot | None:
        parts = topic.split("/")
        if len(parts) < 3:
            return None
        device_id = parts[-2]
        with self._lock:
            current = self._snapshots.get(device_id) or DeviceSnapshot(device_id=device_id)
            current.online = status.online
            self._snapshots[device_id] = current
            return current
