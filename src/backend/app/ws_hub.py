"""WebSocket 连接池：向浏览器批量推送遥测与告警，避免每条消息逐连接遍历的开销。"""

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
        """MQTT 线程回调中调用：只入队，由广播协程统一发送。"""
        self._pending.append(message)

    async def flush(self) -> None:
        """把累积消息按 1~2 秒窗口批量推送给所有客户端。"""
        if not self._pending or not self._clients:
            self._pending.clear()
            return
        batch, self._pending = self._pending, []
        payload = json.dumps(
            {"type": "telemetry_batch", "ts": int(time.time() * 1000), "items": batch},
            ensure_ascii=False,
        )
        dead: list[WebSocket] = []
        async with self._lock:
            for ws in list(self._clients):
                try:
                    await ws.send_text(payload)
                except Exception:
                    dead.append(ws)
            for ws in dead:
                self.unregister(ws)

    async def run(self) -> None:
        while True:
            await asyncio.sleep(self._batch_interval)
            await self.flush()
