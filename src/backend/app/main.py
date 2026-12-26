"""FastAPI 入口。

启动：
    cd src/backend
    uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
"""

from __future__ import annotations

import asyncio
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from .alarm_engine import AlarmEngine
from .config import settings
from .config_manager import ConfigManager
from .db import init_db
from .mqtt_client import MqttBridge
from .routers import alarms, config, devices, health, history
from .store import TelemetryStore
from .ws_hub import WebSocketHub

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    engine = init_db()
    store = TelemetryStore(engine)
    hub = WebSocketHub(batch_interval=1.0)
    alarm_engine = AlarmEngine(store, hub)
    config_manager = ConfigManager(engine)
    app.state.engine = engine
    app.state.store = store
    app.state.ws_hub = hub
    app.state.alarm_engine = alarm_engine
    app.state.config_manager = config_manager

    def on_snapshot(snapshot) -> None:
        alarm_engine.evaluate(snapshot)
        hub.queue({
            "device_id": snapshot.device_id, "template_id": snapshot.template_id,
            "ts": snapshot.ts, "seq": snapshot.seq,
            "quality": snapshot.quality, "online": snapshot.online,
            "values": snapshot.values,
        })

    def on_status(snapshot) -> None:
        alarm_engine.evaluate(snapshot)
        hub.queue_direct({
            "type": "device:status", "device_id": snapshot.device_id,
            "online": snapshot.online, "ts": snapshot.ts,
        })

    bridge = MqttBridge(settings, on_snapshot, store, on_status, config_manager.set_reload_result)
    app.state.mqtt_bridge = bridge
    bridge.start()

    broadcaster = asyncio.create_task(hub.run())
    try:
        yield
    finally:
        broadcaster.cancel()
        bridge.stop()


app = FastAPI(
    title="IoT 微模块监控后端",
    version="0.4.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

app.include_router(health.router, prefix="/api")
app.include_router(devices.router, prefix="/api")
app.include_router(history.router, prefix="/api")
app.include_router(alarms.router, prefix="/api")
app.include_router(config.router, prefix="/api")


@app.websocket("/ws/telemetry")
async def telemetry_ws(ws: WebSocket) -> None:
    hub: WebSocketHub = ws.app.state.ws_hub
    await hub.register(ws)
    try:
        # 首帧下发全量快照与活动告警，后续只收批量增量，避免前端刷新空洞
        for snapshot in ws.app.state.mqtt_bridge.snapshots():
            await ws.send_json({
                "type": "snapshot", "device_id": snapshot.device_id,
                "template_id": snapshot.template_id, "ts": snapshot.ts,
                "seq": snapshot.seq, "quality": snapshot.quality,
                "values": snapshot.values, "online": snapshot.online,
            })
        await ws.send_json({"type": "alarm:snapshot",
                            "items": ws.app.state.alarm_engine.active_alarms()})
        while True:
            await ws.receive_text()  # 仅用于保活/检测断连
    except WebSocketDisconnect:
        pass
    finally:
        hub.unregister(ws)


# 可选托管前端构建产物：本地 Demo 一键启动时由 deploy/start.sh 设置
# IOT_FRONTEND_DIST / IOT_DEMO_DIST，使同源访问 /api 与 /ws，无需改动 nginx。
# 未设置时保留纯 JSON 根路径，生产环境仍由外部静态服务器/反向代理托管前端。
_demo_dist = os.getenv("IOT_DEMO_DIST", "").strip()
if _demo_dist and Path(_demo_dist, "index.html").is_file():
    app.mount("/demo", StaticFiles(directory=_demo_dist, html=True), name="demo")

_frontend_dist = os.getenv("IOT_FRONTEND_DIST", "").strip()
if _frontend_dist and Path(_frontend_dist, "index.html").is_file():
    app.mount("/", StaticFiles(directory=_frontend_dist, html=True), name="frontend")
else:
    @app.get("/")
    def index() -> dict:
        return {"name": "iot-backend", "docs": "/docs", "health": "/api/health"}
