"""WebSocket 连接池：向浏览器批量推送遥测与状态/告警，避免每条消息逐连接遍历的开销。"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any

from fastapi import WebSocket


class WebSocketHub:
    def __init__(self, batch_interval: float = 1.0) -> None:
        self._clients: set[WebSocket] = set()
        self._pending: list[dict[str, Any]] = []
        self._pending_direct: list[dict[str, Any]] = []
        self._batch_interval = batch_interval
        self._lock = asyncio.Lock()

    async def register(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def unregister(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    @property
    def client_count(self) -> int:
        return len(self._clients)

    def queue(self, message: dict[str, Any]) -> None:
        """MQTT 线程回调中调用：遥测增量入队，由广播协程按窗口批量发送。"""
        self._pending.append(message)

    def queue_direct(self, message: dict[str, Any]) -> None:
        """状态/告警等事件消息，单独成帧推送，不并入 telemetry_batch。"""
        self._pending_direct.append(message)

    async def flush(self) -> None:
        """把累积消息按 1~2 秒窗口批量推送给所有客户端。"""
        messages: list[str] = []
        if self._pending:
            batch, self._pending = self._pending, []
            messages.append(json.dumps(
                {"type": "telemetry_batch", "ts": int(time.time() * 1000), "items": batch},
                ensure_ascii=False,
            ))
        if self._pending_direct:
            direct, self._pending_direct = self._pending_direct, []
            messages.extend(json.dumps(msg, ensure_ascii=False) for msg in direct)
        if not messages or not self._clients:
            return
        dead: list[WebSocket] = []
        async with self._lock:
            for ws in list(self._clients):
                try:
                    for payload in messages:
                        await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.unregister(ws)

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self._batch_interval)
            await self.flush()
