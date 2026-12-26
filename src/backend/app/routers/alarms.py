"""告警 REST API：查询、确认、静默与备注（阶段 3）。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

router = APIRouter(prefix="/alarms", tags=["alarms"])


class AckBody(BaseModel):
    by: str = "operator"
    note: str | None = None


class SilenceBody(BaseModel):
    duration_s: int = Query(300, ge=1, le=86400)
    note: str | None = None


class NoteBody(BaseModel):
    note: str


@router.get("")
def list_alarms(
    request: Request,
    state: str | None = Query(None, description="active / acked / silenced / cleared"),
    device_id: str | None = Query(None),
    level: str | None = Query(None, description="info / warning / critical"),
    limit: int = Query(200, ge=1, le=2000),
) -> list[dict[str, Any]]:
    engine = request.app.state.alarm_engine
    return engine.list_alarms(state=state, device_id=device_id, level=level, limit=limit)


@router.post("/{alarm_id}/ack")
def ack_alarm(alarm_id: str, body: AckBody, request: Request) -> dict[str, Any]:
    result = request.app.state.alarm_engine.ack(alarm_id, by=body.by, note=body.note)
    if result is None:
        raise HTTPException(status_code=404, detail=f"active alarm {alarm_id} not found")
    return result


@router.post("/{alarm_id}/silence")
def silence_alarm(alarm_id: str, body: SilenceBody, request: Request) -> dict[str, Any]:
    result = request.app.state.alarm_engine.silence(alarm_id, duration_s=body.duration_s, note=body.note)
    if result is None:
        raise HTTPException(status_code=404, detail=f"active alarm {alarm_id} not found")
    return result


@router.post("/{alarm_id}/note")
def note_alarm(alarm_id: str, body: NoteBody, request: Request) -> dict[str, Any]:
    result = request.app.state.alarm_engine.add_note(alarm_id, body.note)
    if result is None:
        raise HTTPException(status_code=404, detail=f"alarm {alarm_id} not found")
    return result
