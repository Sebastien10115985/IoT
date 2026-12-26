"""历史遥测查询与降采样（阶段 2）。"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter(prefix="/history", tags=["history"])


@router.get("")
def get_history(
    request: Request,
    device_id: str = Query(..., description="设备 ID"),
    key: str | None = Query(None, description="可选测点名；不填返回该设备所有测点"),
    start: int | None = Query(None, description="起始毫秒时间戳（含）"),
    end: int | None = Query(None, description="结束毫秒时间戳（含）"),
    limit: int = Query(1000, ge=1, le=10000, description="返回点数上限"),
    bucket_ms: int | None = Query(None, ge=1, description="降采样窗口毫秒数；为空返回原始点"),
) -> dict:
    if start is not None and end is not None and end < start:
        raise HTTPException(status_code=400, detail="end must be >= start")
    store = request.app.state.store
    return store.history(
        device_id=device_id,
        key=key,
        start=start,
        end=end,
        limit=limit,
        bucket_ms=bucket_ms,
    )
