# 阶段 0：可验证基线与未验证项记录

记录日期：2026-12-26；基线提交：`3ab9240`（`master`，工作区干净）。

## 1. 执行环境

- 当前主机：**Windows 11（MINGW64_NT-10.0-26300）**，不是目标 Linux 服务器。
- 可用：Git、`C:/kwg/IoT/.venv`（Python 3.14.3，已安装 fastapi 0.168.5 / uvicorn 0.58.0 / paho-mqtt 2.2.0 / pydantic 2.14.4 / SQLAlchemy 2.1.10）；`src/frontend/node_modules` 已存在。
- 缺失：CMake、Ninja、GCC/Clang、Node.js/npm、Mosquitto、Linux 运行环境。

## 2. 已执行的验证

| 项目 | 命令 | 结果 |
| --- | --- | --- |
| Git 状态 | `git status` | `On branch master`, `nothing to commit, working tree clean` |
| 后端基础接口 | `.venv/Scripts/python.exe -m uvicorn app.main:app --app-dir src/backend --host 127.0.0.1 --port 8000`，再请求 `/`、`/api/health`、`/api/devices`、`/api/devices/MM01-TH-01`、`/docs` | 通过：`/`、`/api/health`、`/api/devices`、`/docs` 均 200；`/api/devices/MM01-TH-01` 返回 404（无数据符合预期） |

`/api/health` 返回：`{"status":"ok","mqtt":"connected","devices":0,"ws_clients":0}`。

## 3. 未验证项（不得声称通过）

| 项目 | 原因 | 后续验证方式 |
| --- | --- | --- |
| Linux 采集器编译 | 当前主机为 Windows 且无 CMake/Ninja/GCC，非 Linux 环境 | 在目标 Linux 服务器执行 README 第 4.2 节命令 |
| Windows 采集器编译 | 本机无 CMake 与 C 编译器 | 安装 VS 2022 C++ 工作负载后执行 README 第 6 节，或在 Linux 上验证 |
| 前端 `vue-tsc` 类型检查与 Vite 构建 | 本机无 Node.js/npm（尽管 `node_modules` 已就位） | 安装 Node ≥20.19 后执行 `npm run type-check --prefix src/frontend`、`npm run build --prefix src/frontend` |
| 整条链路联调（模拟器/采集器→Mosquitto→后端→前端） | 无 Mosquitto、无采集器可执行文件、无 Node | 阶段 1 在 Linux 环境完成 |

## 4. 基线发现的问题（修复记录）

1. `/api/health` 的 `mqtt` 字段仅判断 `MqttBridge` 对象是否存在，未反映真实 Broker 连接状态；无 Broker 时仍返回 `"connected"`。——**阶段 2 已修复**：改为读取 `bridge.connected`。
2. 采集器当前每个测点单独发一帧遥测，`seq` 为进程内全局自增，且缺少 `template_id`；后端仅按 `ts` 去重。——**阶段 2 已修复**：采集器改为设备级聚合帧（含 `template_id`、每设备 `seq`），后端按 `(device_id, seq)` 严格幂等与乱序丢弃。
3. 采集器 LWT 主题为 `{prefix}/service/status`，后端订阅 `{prefix}/+/status` 会把 `service` 当成设备写入快照。——**阶段 2 已修复**：`service` 作为采集进程状态单独处理，LWT 离线时扩散到其下所有设备。

## 5. 阶段 0 设计文档产出

- `docs/message-contract.md` — Topic、遥测/状态/告警/WS 契约及现状差异
- `docs/database-model.md` — SQLite + SQLAlchemy 关系模型与历史查询/降采样
- `docs/alarm-state-machine.md` — 告警规则、状态流转、抑制与持久化
