"""设备与测点查询（只读）。

下行写控制（方案 5.4 的 command 主题）默认不开放，需单独评审后实现并记录操作审计。
"""

from fastapi import APIRouter, HTTPException, Request

from ..schemas import DeviceSnapshot

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=list[DeviceSnapshot])
def list_devices(request: Request) -> list[DeviceSnapshot]:
    return request.app.state.mqtt_bridge.snapshots()


@router.get("/{device_id}", response_model=DeviceSnapshot)
def get_device(device_id: str, request: Request) -> DeviceSnapshot:
    snapshot = request.app.state.mqtt_bridge.get(device_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail=f"device {device_id} not found")
    return snapshot
