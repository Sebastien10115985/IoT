"""健康检查与运行状态。"""

from fastapi import APIRouter, Request

router = APIRouter(tags=["system"])


@router.get("/health")
def health(request: Request) -> dict:
    bridge = getattr(request.app.state, "mqtt_bridge", None)
    hub = getattr(request.app.state, "ws_hub", None)
    return {
        "status": "ok",
        "mqtt": "connected" if bridge and bridge.connected else "disconnected",
        "devices": len(bridge.snapshots()) if bridge else 0,
        "ws_clients": hub.client_count if hub else 0,
    }
