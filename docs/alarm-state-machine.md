# 告警状态机草案（阶段 0 基线）

> 依据《物联网demo方案.docx》第八章与 `src/backend/app/schemas/telemetry.py` 的 `AlarmEvent`。
> 阶段 3 实现；本文定义规则、状态流转、抑制策略与持久化要求。

## 1. 告警规则与级别

| 规则类型 | 判定来源 | 说明 |
| --- | --- | --- |
| `threshold` | 遥测 `values[key]` | 上限 / 下限 / 上下限；阈值取点表 `low`/`high` 或 `alarm_rules.params_json` |
| `rate_of_change` | 相邻遥测差值 / 时间差 | 变化率超过阈值且持续 N 个周期 |
| `comm_lost` | status retained / LWT / `quality=bad` | 设备离线或连续采集失败，抑制其下属测点次生告警 |

级别映射（对应方案「提示 / 一般 / 严重 / 危急」与现有 `AlarmEvent.level`）：

| 方案级别 | `level` | 典型场景 |
| --- | --- | --- |
| 提示 | `info` | 轻微偏离、恢复通知 |
| 一般 | `warning` | 越上限/下限、质量变差 |
| 严重 / 危急 | `critical` | 大幅越限、通信中断、关键设备离线 |

## 2. 状态机

```text
                 去抖满足（连续 N 周期触发）且未被抑制
  [OK] ──────────────────────────────────────────────▶ [ACTIVE]
   ▲                                                      │
   │                                            用户确认   │  连续 M 周期恢复正常
   │                                        ┌─────────────┼──────────────┐
   │                                        ▼             │              ▼
   │                                    [ACKED]           │          [CLEARED]
   │                                        │             │              ▲
   │                               用户静默   │             │              │
   │                                        ▼             │              │
   │                                  [SILENCED] ─────────┼──────────────┘
   │                                                      │
   └──────────────── 重新越限（去抖满足） ◀─────────────────┘
```

- `OK`：无活动告警。
- `ACTIVE`：已触发、未确认；推送 `alarm:new`，写入 `alarm_events`（`state=active`）。
- `ACKED`：已人工确认但条件仍存在；确认后不再重复推送 `alarm:new`。
- `SILENCED`：静默至 `silenced_until`；期间抑制重复通知，条件恢复仍可自动闭合。
- `CLEARED`：连续 M 个周期回到正常区间或通信恢复；写 `cleared_at`，推送 `alarm:resolved`。重新触发时新建或复用活动记录，保证 `alarm_id` 稳定且历史可追溯。

### 去抖、恢复与抑制

1. **触发去抖**：连续 `N`（默认 3）个采集周期满足越限条件才进入 `ACTIVE`，避免单点抖动。
2. **恢复条件**：连续 `M`（默认 3）个周期回到正常区间（含迟滞死区）才置 `CLEARED`，记录持续时长 `cleared_at - raised_at`。
3. **重复告警抑制**：同一 `alarm_id` 在 `ACTIVE`/`ACKED`/`SILENCED` 期间只产生一条活动告警，不重复入库；可配置重复通知间隔。
4. **上游抑制**：设备 `online=false` 或 `quality=bad/stale` 时，只产生 `comm_lost` 告警，抑制该设备所有测点的阈值/变化率次生告警；恢复后按当前遥测重新评估。
5. **告警风暴防护**：批量遥测进入单一评估队列，按固定窗口合并评估，避免每条消息触发全量遍历。

## 3. 持久化与重启恢复

- 活动告警写入 SQLite `alarm_events`（见 `database-model.md`），`alarm_id` 幂等。
- 后端启动时加载 `state IN ('active','acked','silenced')` 的记录到内存告警表；随后由 retained `status`/`telemetry` 对齐当前设备状态，决定继续活动或自动恢复。
- 确认、静默、备注操作通过 REST API 写入并广播，重启不丢失。

## 4. 对外接口

- REST：`GET /api/alarms`（可按 `state`/`device_id`/`level` 筛选）、`POST /api/alarms/{alarm_id}/ack`、`POST /api/alarms/{alarm_id}/silence`、`POST /api/alarms/{alarm_id}/note`。
- WebSocket：`alarm:new`、`alarm:resolved`，并随 `snapshot` 下发当前活动告警列表（供前端重连对齐）。
- 前端联动：活动告警按 `device_id` 映射到 2D/3D 设备，调用 `ModelManager.setAlarm(deviceId, true)`；恢复后置 `false`，不重建 Three.js 场景。

## 5. 验收要点

- 模拟越限只产生 1 条活动告警（去抖抑制抖动），恢复后自动 `CLEARED`。
- 模拟设备断线只产生 `comm_lost` 告警，无测点次生告警。
- 后端重启后活动告警仍可查询，已恢复告警保留历史。
