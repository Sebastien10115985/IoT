"""MQTT 订阅：消费采集服务上报的遥测与在线状态，交给持久化存储层。

注意：paho-mqtt 2.x 使用回调 API v2（CallbackAPIVersion.VERSION2），与 1.x 不兼容。
"""

from __future__ import annotations

import json
import logging
from typing import Callable

import paho.mqtt.client as mqtt

from .config import Settings
from .schemas import DeviceSnapshot, DeviceStatus, TelemetryMessage
from .store import TelemetryStore

log = logging.getLogger(__name__)

SnapshotCallback = Callable[[DeviceSnapshot], None]
StatusCallback = Callable[[DeviceSnapshot], None]
ConfigStatusCallback = Callable[[dict], None]


class MqttBridge:
    """订阅遥测、在线状态与配置重载结果，发布配置重载命令。"""

    def __init__(
        self,
        settings: Settings,
        on_snapshot: SnapshotCallback,
        store: TelemetryStore,
        on_status: StatusCallback | None = None,
        on_config_status: ConfigStatusCallback | None = None,
    ) -> None:
        self._settings = settings
        self._on_snapshot = on_snapshot
        self._on_status = on_status
        self._on_config_status = on_config_status
        self._store = store
        self._connected = False
        self._client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id="iot-backend",
            protocol=mqtt.MQTTv5,
        )
        if settings.mqtt_username:
            self._client.username_pw_set(settings.mqtt_username, settings.mqtt_password)
        self._client.on_connect = self._handle_connect
        self._client.on_disconnect = self._handle_disconnect
        self._client.on_message = self._handle_message

    # -- 生命周期 -----------------------------------------------------------
    def start(self) -> None:
        self._client.connect_async(self._settings.mqtt_host, self._settings.mqtt_port, keepalive=30)
        self._client.loop_start()
        log.info("MQTT bridge started: %s:%s", self._settings.mqtt_host, self._settings.mqtt_port)

    def stop(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def store(self) -> TelemetryStore:
        return self._store

    def snapshots(self) -> list[DeviceSnapshot]:
        return self._store.snapshots()

    def get(self, device_id: str) -> DeviceSnapshot | None:
        return self._store.get(device_id)

    def publish_config_reload(self, command: dict) -> None:
        topic = f"{self._settings.mqtt_topic_prefix}/config/reload"
        self._client.publish(topic, json.dumps(command, ensure_ascii=False), qos=1)
        log.info("published config reload command: %s", topic)

    # -- paho 回调 ----------------------------------------------------------
    def _handle_connect(self, client, userdata, flags, reason_code, properties) -> None:
        self._connected = reason_code.value == 0 if hasattr(reason_code, "value") else True
        prefix = self._settings.mqtt_topic_prefix
        client.subscribe(f"{prefix}/+/telemetry", qos=1)
        client.subscribe(f"{prefix}/+/status", qos=1)
        client.subscribe(f"{prefix}/config/status", qos=1)
        log.info("MQTT subscribed: %s (+/telemetry, +/status, config/status), rc=%s", prefix, reason_code)

    def _handle_disconnect(self, client, userdata, disconnect_flags, reason_code, properties) -> None:
        self._connected = False
        log.warning("MQTT disconnected: rc=%s", reason_code)

    def _handle_message(self, client, userdata, msg) -> None:
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
            if msg.topic.endswith("/telemetry"):
                snapshot = self._store.accept(TelemetryMessage.model_validate(payload))
                if snapshot is not None:
                    self._on_snapshot(snapshot)
            elif msg.topic.endswith("/config/status"):
                if self._on_config_status:
                    self._on_config_status(payload)
            elif msg.topic.endswith("/status"):
                self._handle_status(msg.topic, DeviceStatus.model_validate(payload))
            else:
                return
        except Exception as exc:  # 非法报文只记录，不中断订阅循环
            log.warning("drop invalid message on %s: %s", msg.topic, exc)

    def _handle_status(self, topic: str, status: DeviceStatus) -> None:
        parts = topic.split("/")
        if len(parts) < 3:
            return
        device_id = parts[-2]
        if device_id == "service":
            # 采集进程 LWT：只把离线状态扩散到该进程下的设备
            if not status.online:
                for snapshot in self._store.mark_service_offline(status.reason or "lwt"):
                    if self._on_status:
                        self._on_status(snapshot)
            return
        snapshot = self._store.update_status(device_id, status.online, status.ts, status.reason)
        if self._on_status:
            self._on_status(snapshot)
