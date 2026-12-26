# 数据库模型草案（阶段 0 基线）

> Demo 默认 SQLite + SQLAlchemy，数据库文件默认 `iot.db`（可通过 `IOT_DATABASE_URL` 切换，
> 例如 `postgresql+psycopg://...`）。所有时间字段统一为毫秒时间戳（int64，UTC）。
> 依据《物联网demo方案.docx》第四章、第七章、第八章。

## 1. 关系模型与职责

| 表 | 职责 | 生命周期 |
| --- | --- | --- |
| `devices` | 设备实例：连接参数、所属微模块/机柜、轮询策略、模型绑定、在线状态 | 配置管理维护 |
| `param_templates` | 参数模板：`template_id`、名称、备注 | 配置管理维护 |
| `points` | 测点定义：功能码、寄存器地址、类型、字序、缩放偏移、单位、阈值、告警规则参数 | 配置管理维护 |
| `telemetry` | 遥测历史：设备/测点/时间/值/质量 | 采集写入，按保留策略清理 |
| `alarm_rules` | 告警规则：阈值、变化率、通信中断、去抖与恢复周期、级别 | 配置管理维护 |
| `alarm_events` | 告警记录：触发值、阈值、级别、状态、确认/静默/备注、发生与恢复时间 | 告警引擎维护，需持久化活动告警 |
| `config_versions` | 版本化配置快照与生效状态 | 配置热加载维护（阶段 4） |

## 2. 字段设计

### devices
- `device_id` PK, str(48) — 全局唯一，如 `MM01-TH-01`
- `device_name` str(64)
- `site` / `module_id` / `cabinet_id` str(32) — 用于 Topic 与 2D/3D 定位
- `template_id` FK → `param_templates.template_id`
- `protocol` enum(`modbus-tcp`, `simulator`) — 本期预留 `modbus-rtu`
- `host` str(64), `port` int, `slave_id` int(1~247)
- `poll_interval_ms` int（默认 2000~5000）, `timeout_ms` int, `retry` int
- `enabled` bool
- `model_binding` str(64) — 3D Mesh 名称或 `userData` 标识
- `online` bool, `last_ts` int64, `last_quality` str — 最近运行状态（重启后由 retained status 对齐）

### param_templates
- `template_id` PK, str(48)（如 `ID1`）
- `name` str(64), `description` str(255)

### points
- `id` PK（自增）
- `template_id` FK → `param_templates.template_id`
- `key` str(32) — 同一模板内唯一，与遥测 `values` 键严格一致；联合唯一 `(template_id, key)`
- `fc` smallint（03/04，预留 01/02）
- `addr` int, `count` int
- `type` enum(`int16`, `uint16`, `int32`, `uint32`, `float32`)
- `byte_order` enum(`ABCD`, `BADC`, `CDAB`, `DCBA`)
- `scale` float（默认 1.0）, `offset` float（默认 0.0）, `unit` str(16)
- `low` float null, `high` float null — 阈值，null 表示不启用

> 采集器 `configs/points.example.json` 与上述 `devices`/`points` 字段保持一致；阶段 4 统一后端模型与采集器 JSON Schema，并支持版本化导出。

### telemetry
- `id` PK（自增）
- `device_id` str(48)（索引）
- `key` str(32)
- `ts` int64（索引，联合索引 `(device_id, key, ts)`）
- `value` float, `quality` enum(`good`, `bad`, `stale`)
- `seq` uint64 — 写入幂等键的一部分
- 幂等约束：唯一索引 `(device_id, seq)`（若 seq 为设备级）或 `(device_id, key, ts)`，配合阶段 2 的 `(device_id, seq)` 去重策略，避免 QoS 1 重传导致重复写库。

### alarm_rules
- `rule_id` PK
- `device_id` null 或 `template_id` null — 规则绑定到具体设备或模板
- `key` str(32) null — 通信中断规则可为空
- `kind` enum(`threshold`, `rate_of_change`, `comm_lost`)
- `params_json` text — 上下限、变化率阈值、去抖周期 N、恢复周期 M、重复抑制窗口等
- `level` enum(`info`, `warning`, `critical`)
- `enabled` bool

### alarm_events
- `alarm_id` PK, str(128) — 稳定键，如 `{device_id}:{key}:{rule_kind}`，保障活动告警幂等
- `device_id` str(48), `key` str(32), `rule_id` str(64) null
- `level` enum, `state` enum(`active`, `acked`, `silenced`, `cleared`)
- `trigger_value` float null, `threshold` float null, `message` str(255)
- `raised_at` int64, `cleared_at` int64 null, `last_seen_at` int64
- `ack_at` int64 null, `ack_by` str(64) null, `silenced_until` int64 null
- `note` str(512) null
- 索引：`(state, raised_at)`、`(device_id, state)`

活动告警持久化：后端重启后从 `alarm_events` 读取 `state != cleared` 的记录恢复内存告警状态，保证不丢失。

### config_versions
- `version` PK（自增）, `created_at` int64, `applied_at` int64 null
- `checksum` str(64), `payload_json` text, `status` enum(`validated`, `applied`, `rejected`)

## 3. 历史查询与降采样

`GET /api/history` 参数：`device_id`、可选 `key`、`start`、`end`（毫秒时间戳）、`limit`（默认 1000，上限 10000）、可选 `bucket_ms`（降采样窗口）。

- 无 `bucket_ms`：按 `ts` 升序返回原始点，受 `limit` 限制。
- 有 `bucket_ms`：按 `floor(ts / bucket_ms)` 分组，输出每组 `avg`/`min`/`max`/`count`（首版返回 `avg` 与 `count`），SQL 侧用 `GROUP BY` 完成，避免全量拉取到内存。
- 降采样语义与自动化测试在阶段 2 固化。

## 4. 保留与备份

- Demo 期 SQLite 单文件；`telemetry` 按保留周期（如 30 天）定期清理，避免无限增长。
- 预留通过 `IOT_DATABASE_URL` 切换到 PostgreSQL；遥测数据量大时再按方案切换 VictoriaMetrics 等时序库，业务层接口不变。
- 生产备份策略（含 WAL 归档、定期备份）在阶段 7 实现。
