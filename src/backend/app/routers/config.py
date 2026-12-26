"""配置管理 REST API（阶段 4）：设备/模板/测点 CRUD、版本化导出与采集器重载。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from ..config_manager import ConfigValidationError

router = APIRouter(prefix="/config", tags=["config"])


def _bad_request(exc: ConfigValidationError) -> JSONResponse:
    return JSONResponse(status_code=422, content={"detail": "invalid configuration", "errors": exc.errors})


@router.get("")
def get_config(request: Request) -> dict[str, Any]:
    manager = request.app.state.config_manager
    return manager.export_table()


@router.get("/versions")
def list_versions(request: Request) -> list[dict[str, Any]]:
    return request.app.state.config_manager.versions()


@router.get("/versions/{version}")
def get_version(version: int, request: Request) -> dict[str, Any]:
    payload = request.app.state.config_manager.get_version(version)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"config version {version} not found")
    return payload


@router.get("/export")
def export_config(request: Request, version: int | None = Query(None)) -> dict[str, Any]:
    manager = request.app.state.config_manager
    if version is None:
        return manager.export_table()
    payload = manager.get_version(version)
    if payload is None:
        raise HTTPException(status_code=404, detail=f"config version {version} not found")
    return {**payload, "config_version": version}


@router.post("/validate")
def validate_config(request: Request, table: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        validated = request.app.state.config_manager.validate(table)
        return {"valid": True, "device_count": len(validated["devices"])}
    except ConfigValidationError as exc:
        return {"valid": False, "errors": exc.errors}


@router.get("/reload/status")
def reload_status(request: Request) -> dict[str, Any]:
    manager = request.app.state.config_manager
    return {"effective_version": manager._effective_version, "result": manager.reload_result}


@router.post("/reload")
def trigger_reload(request: Request) -> dict[str, Any]:
    """发布 MQTT 重载命令给采集器；采集器返回 config/status 后可在 /reload/status 查询。"""
    manager = request.app.state.config_manager
    command = manager.reload_command()
    bridge = request.app.state.mqtt_bridge
    bridge.publish_config_reload(command)
    return {"status": "pending", **command}


@router.post("/templates")
def upsert_template(request: Request, body: dict[str, Any] = Body(...)) -> dict[str, Any]:
    tid = body.get("template_id")
    if not tid:
        raise HTTPException(status_code=422, detail="template_id is required")
    try:
        return request.app.state.config_manager.upsert_template(
            tid, body.get("name", ""), body.get("description", ""), body.get("points")
        )
    except ConfigValidationError as exc:
        return _bad_request(exc)


@router.delete("/templates/{template_id}")
def delete_template(template_id: str, request: Request) -> dict[str, Any]:
    try:
        return request.app.state.config_manager.delete_template(template_id)
    except ConfigValidationError as exc:
        return _bad_request(exc)


@router.post("/templates/{template_id}/points")
def upsert_point(template_id: str, request: Request, point: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return request.app.state.config_manager.upsert_point(template_id, point)
    except ConfigValidationError as exc:
        return _bad_request(exc)


@router.delete("/templates/{template_id}/points/{key}")
def delete_point(template_id: str, key: str, request: Request) -> dict[str, Any]:
    try:
        return request.app.state.config_manager.delete_point(template_id, key)
    except ConfigValidationError as exc:
        return _bad_request(exc)


@router.post("/devices")
def upsert_device(request: Request, device: dict[str, Any] = Body(...)) -> dict[str, Any]:
    try:
        return request.app.state.config_manager.upsert_device(device)
    except ConfigValidationError as exc:
        return _bad_request(exc)


@router.delete("/devices/{device_id}")
def delete_device(device_id: str, request: Request) -> dict[str, Any]:
    try:
        return request.app.state.config_manager.delete_device(device_id)
    except ConfigValidationError as exc:
        return _bad_request(exc)
