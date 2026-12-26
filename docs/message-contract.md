# 消息契约草案（阶段 0 基线）

> 依据《物联网demo方案.docx》第五章、第七章及现有 `src/backend/app/schemas/telemetry.py`、`src/collector/src/mqtt_publisher.c`。
> 本文件是后续阶段统一 Topic、字段与推送格式的依据；与现状不一致处标明迁移目标。

## 1. Topic 规范

统一前缀由环境变量 / 命令行参数配置，目标值为 `dc/{site}/{module}`，例如 `dc/site01/mm01`。
现有采集器与后端默认 `iot/mm01` 仍可运行，只需把前缀改为 `dc/site01/mm01` 即可匹配目标层级，无需改动订阅通配逻辑。

| Topic | 方向 | QoS | Retained | 说明 |
| --- | --- | --- | --- | --- |
| `{prefix}/{device_id}/telemetry` | 采集 → Broker | 1 | false | 设备级遥测聚合帧 |
| `{prefix}/{device_id}/status` | 采集 → Broker | 1 | true | 单设备在线状态（周期发布） |
| `{prefix}/service/status` | 采集 → Broker | 1 | true | 采集进程 LWT，掉线时 `{"online":false,"reason":"lwt"}` |
| `{prefix}/{device_id}/alarm` | 后端 → Broker | 1 | false | 告警事件（可选镜像；主通道为后端入库 + WebSocket） |
| `{prefix}/{device_id}/command` | 后端 → 采集 | 1 | false | 预留下行控制，本期不启用 |
| `{prefix}/config/reload` | 后端 → 采集 | 1 | false | 配置重载命令 `{"version":N,"config_path":"...","checksum":"..."}` |
| `{prefix}/config/status` | 采集 → 后端 | 1 | false | 重载结果 `{"version":N,"status":"applied"/"rejected","reason":"..."}` |

`prefix` 建议格式：`dc/{site}/{module}`；`device_id` 全局唯一，如 `MM01-TH-01`。
服务端订阅 `{prefix}/+/telemetry` 与 `{prefix}/+/status`，因此 `service/status` 也会命中 `+` 位置，后端需将 `device_id == "service"` 作为采集进程状态单独处理，不得当成设备写入快照。

## 2. 遥测消息（目标契约）

```json
{
  "device_id": "MM01-TH-01",
  "template_id": "ID1",
  "ts": 1766556000000,
  "seq": 1024,
  "quality": "good",
  "values": {"temperature": 23.5, "humidity": 48.2}
}
```

| 字段 | 类型 | 约定 |
| --- | --- | --- |
| `device_id` | string | 唯一设备标识，与点表、3D `userData.deviceId` 一致 |
| `template_id` | string | 参数模板 ID，如 `ID1`；阶段 2 补齐 |
| `ts` | int64 | 采集时刻毫秒时间戳，由采集端打点 |
| `seq` | uint32 | **每设备**单调递增序号，用于去重与乱序检测 |
| `quality` | enum | `good` / `bad` / `stale` |
| `values` | object | 键名必须与点表 `point.key` 严格一致，值为工程量（已按 `raw*scale+offset` 换算） |

单位、告警阈值等元信息随点表/模板下发，不重复放在每帧遥测中，以降低带宽。

### 现状与目标差异（阶段 2 迁移点）

- 当前 `mqtt_publisher.c` 的每个测点单独发一帧，仅包含单键 `values`；目标为**一次设备轮询聚合成一帧**。
- 当前 `seq` 是采集器进程内全局自增（`++p->seq`），且跨设备共用；目标为每设备独立单调序号。
- 当前 `TelemetryMessage` 缺少 `template_id`；目标补齐为必填。
- 当前后端 `_merge()` 仅按 `ts` 丢弃旧帧；目标实现严格 `(device_id, seq)` 幂等与乱序缓存/丢弃策略：同一 `seq` 重复到达直接忽略，`seq` 大于当前值更新，`seq` 小于当前值视为乱序丢弃并记录计数。

## 3. 在线状态与 LWT

```json
{"online": true, "ts": 1766556000000, "reason": "normal"}
```

- `online`：布尔；`reason` 取 `normal` / `lwt` / `shutdown`。
- `status` 与 LWT 均 `retained=true`，新订阅者立即获得当前在线状态。
- 采集进程 LWT 发往 `{prefix}/service/status`；后端收到 `service` 离线后，把该采集进程下的设备统一标记为离线并触发「通信中断」告警判定，避免依赖后端超时轮询。
- 后端 `DeviceStatus` 模型在阶段 2 扩展可选 `ts`、`reason` 字段，保持对旧两字段报文的兼容。

## 4. 告警事件（后端产出）

告警主通道为后端入库 + WebSocket 推送；如需镜像到 Broker，使用 `{prefix}/{device_id}/alarm`：

```json
{
  "alarm_id": "MM01-TH-01:temperature:high",
  "device_id": "MM01-TH-01",
  "key": "temperature",
  "level": "warning",
  "state": "active",
  "message": "temperature 32.0C 超过上限 30C",
  "raised_at": 1766556000000,
  "cleared_at": null
}
```

级别 `level`：`info`（提示）/ `warning`（一般）/ `critical`（严重/危急，具体映射见 `alarm-state-machine.md`）。

## 5. 后端 WebSocket 推送

前端只连接 `ws://{host}/ws/telemetry`，不直接连 Broker。消息类型：

| `type` | 时机 | 载荷 |
| --- | --- | --- |
| `snapshot` | 建连/重连后首帧 | 全量设备当前值、在线状态 |
| `alarm:snapshot` | 建连/重连后次帧 | 当前活动/已确认/静默告警列表（`items`） |
| `telemetry_batch` | 每 1~2 秒窗口 | `items[]` 批量增量，含 `device_id, ts, seq, quality, online, values` |
| `alarm:new` | 告警触发 | 活动告警对象 |
| `alarm:resolved` | 告警恢复 | 已闭合告警对象（含 `cleared_at`） |
| `device:status` | 在线状态变化 | `device_id, online, ts, reason` |

重连流程：先发 `snapshot` 对齐全量，再恢复 `telemetry_batch` 增量；前端按 `ts`/`seq` 丢弃乱序帧。

## 6. REST API 约定（供阶段 2~4 对齐）

- `GET /api/health`、`GET /api/devices`、`GET /api/devices/{device_id}`（现有）
- `GET /api/history?device_id=&key=&start=&end=&limit=&bucket=`（阶段 2）
- `GET /api/alarms`、`POST /api/alarms/{alarm_id}/ack`、`POST /api/alarms/{alarm_id}/silence`（阶段 3）
- 设备 / 参数模板 / 测点 CRUD：`GET /api/config`、`POST/DELETE /api/config/devices`、`POST/DELETE /api/config/templates`、`POST/DELETE /api/config/templates/{template_id}/points`
- 配置版本与重载：`GET /api/config/export`、`GET /api/config/versions`、`POST /api/config/validate`、`POST /api/config/reload`、`GET /api/config/reload/status`（阶段 4）
