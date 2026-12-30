# IoT 微模块监控系统

数据中心微模块物联网监控开源工程，当前处于代码框架与 Demo 阶段。项目包含 C 采集器、FastAPI 后端和 Vue 3 前端，目标运行环境为 Linux 服务器。

## 1. 基本架构

数据链路：

```text
Modbus TCP 设备
    |
    | 周期轮询、数据换算、质量判断
    v
iot-collector（C）
    |
    | MQTT / QoS 1 / retained 状态 / LWT
    v
Eclipse Mosquitto
    |
    | 订阅遥测与设备状态
    v
FastAPI 后端
    |
    | HTTP API + WebSocket 批量推送
    v
Vue 3 前端（2D / Three.js 3D 监控视图）
```

主要模块：

- `src/collector`：加载 JSON 点表，轮询 Modbus TCP 设备，发布遥测和在线状态。
- `src/backend`：订阅 MQTT，保存内存快照，提供 HTTP API 和 WebSocket。
- `src/frontend`：实时状态管理、2D 监控页面和 Three.js 程序化 3D 模型。
- `configs`：点表和 Mosquitto 配置示例。
- `docs`：架构、接口、数据模型等设计文档，后续持续补充。

## 2. 目录结构

```text
.
├── CMakeLists.txt              # C 采集器顶层构建入口
├── CMakePresets.json           # CMake 预设
├── cmake/                      # 第三方依赖解析
├── configs/                    # 点表、Broker 配置示例
├── docs/                       # 设计文档
├── src/
│   ├── collector/              # C 采集器
│   │   ├── include/            # 采集器公共头文件
│   │   ├── src/                # 采集器实现
│   │   │   └── modbus/         # 内置 libmodbus 3.2.0
│   │   └── third_party/        # 内置 Paho MQTT C、cJSON
│   ├── backend/                # FastAPI 后端
│   └── frontend/               # Vue 3 + TypeScript 前端
├── requirements.txt            # 后端 Python 依赖版本
├── package.json                # npm workspaces 配置
└── LICENSE                     # Apache-2.0
```

## 3. 依赖说明

采集器默认使用随仓库提供的 C 源码，不依赖工作区外另外下载的 libmodbus、Paho 或 cJSON：

| 组件 | 版本 | 用途 | 构建来源 |
| --- | --- | --- | --- |
| libmodbus | 3.2.0 | Modbus 协议访问（当前采集器使用 TCP） | `src/collector/src/modbus` |
| Eclipse Paho MQTT C | 1.3.17 | MQTT 异步客户端 | `src/collector/third_party/paho.mqtt.c` |
| cJSON | 1.7.19 | JSON 点表解析 | `src/collector/third_party/cJSON` |
| Mosquitto | 2.1.x 推荐 | MQTT Broker | Linux 单独安装，不参与采集器链接 |
| OpenSSL | 3.x LTS 推荐 | MQTT TLS | 仅开启 TLS 时使用系统开发包 |

后端依赖由 `requirements.txt` 和 `src/backend/pyproject.toml` 固定；前端依赖由 `src/frontend/package-lock.json` 固定。npm/pip 依赖仍需要首次安装，内置 C 源码不等于完全离线构建。

## 4. Linux 编译

### 4.1 安装构建工具

Ubuntu / Debian：

```bash
sudo apt update
sudo apt install -y build-essential cmake ninja-build
```

要求：CMake 3.16 或更高版本，以及支持 C11 的 GCC/Clang。

### 4.2 编译采集器

在仓库根目录执行：

```bash
cmake -S . -B build/linux -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DIOT_DEPS_MODE=LOCAL \
  -DIOT_COLLECTOR_ENABLE_TLS=OFF

cmake --build build/linux --parallel
```

生成程序：

```text
build/linux/src/collector/iot-collector
```

检查命令行参数：

```bash
./build/linux/src/collector/iot-collector --help
```

默认 `IOT_DEPS_MODE=LOCAL` 只使用仓库内置源码。常用选项：

| CMake 选项 | 默认值 | 说明 |
| --- | --- | --- |
| `IOT_DEPS_MODE` | `LOCAL` | `LOCAL` 使用内置源码；`SYSTEM` 使用系统/vcpkg 依赖 |
| `IOT_COLLECTOR_ENABLE_TLS` | `OFF` | 是否构建支持 MQTT over TLS 的 Paho 静态库 |
| `CMAKE_BUILD_TYPE` | `Debug` | 单配置生成器可设为 `Release` 或 `RelWithDebInfo` |

### 4.3 可选：启用 MQTT TLS

Ubuntu / Debian 先安装 OpenSSL 开发包：

```bash
sudo apt install -y libssl-dev
```

然后使用独立构建目录：

```bash
cmake -S . -B build/linux-tls -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DIOT_COLLECTOR_ENABLE_TLS=ON

cmake --build build/linux-tls --parallel
```

TLS 模式会选择 `paho-mqtt3as-static`。当前采集器的证书路径和 `MQTTAsync_connectOptions.ssl` 配置仍属于后续开发项；该开关目前主要用于验证 TLS 依赖构建，不代表生产 TLS 功能已经完成。

## 5. 运行组件

### 5.1 MQTT Broker

本地 Demo 可安装并启动 Mosquitto：

```bash
sudo apt install -y mosquitto
mosquitto -p 1883
```

局域网或生产配置请参考 `configs/mosquitto.example.conf`。示例中的匿名访问仅限隔离的内网 Demo，生产环境必须启用认证、ACL，并按需启用 TLS。

### 5.2 采集器

```bash
./build/linux/src/collector/iot-collector \
  --config configs/points.example.json \
  --broker tcp://127.0.0.1:1883 \
  --prefix dc/site01/mm01
```

示例点表默认连接 `127.0.0.1:5020`。接入真实设备前，请复制示例并修改设备地址、从站号、寄存器地址、数据类型、字序和轮询周期。普通 `configs/*.json` 已被 Git 忽略，只有 `*.example.json` 会入库。

MQTT 用户名和密码通过环境变量传入：

```bash
export IOT_MQTT_USERNAME="your-user"
export IOT_MQTT_PASSWORD="your-password"
```

### 5.3 FastAPI 后端

要求 Python 3.14 或更高版本：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

uvicorn app.main:app \
  --app-dir src/backend \
  --host 127.0.0.1 \
  --port 8000
```

默认可访问：

- 后端说明：`http://127.0.0.1:8000/`
- 健康检查：`http://127.0.0.1:8000/api/health`
- 设备列表：`http://127.0.0.1:8000/api/devices`
- 历史查询：`http://127.0.0.1:8000/api/history?device_id=MM01-TH-01&key=temperature&start=...&end=...&limit=1000&bucket_ms=60000`
- 告警查询与处理：`GET /api/alarms`、`POST /api/alarms/{alarm_id}/ack`、`POST /api/alarms/{alarm_id}/silence`、`POST /api/alarms/{alarm_id}/note`
- OpenAPI：`http://127.0.0.1:8000/docs`
- WebSocket：`ws://127.0.0.1:8000/ws/telemetry`

MQTT 和 HTTP 配置项见 `.env.example`。应用直接读取环境变量，不会自动加载 `.env` 文件。

遥测数据默认持久化到 SQLite（当前工作目录 `iot.db`，由 `IOT_DATABASE_URL=sqlite:///./iot.db` 控制），可通过该环境变量切换到 PostgreSQL 等 SQLAlchemy 支持的数据库。后端按每设备 `(device_id, seq)` 做严格幂等与乱序丢弃，重启后从数据库恢复序号与设备状态。历史接口支持按测点、起止时间、返回点数限制与 `bucket_ms` 降采样（输出 `avg`/`min`/`max`/`count`）。

告警规则见 `configs/alarm_rules.example.json`（阈值默认从 `configs/points.example.json` 的 `low`/`high` 自动生成，另可配置变化率），支持去抖、迟滞恢复、重复抑制、通信中断次生告警抑制、确认/静默/备注与活动告警持久化；WebSocket 推送 `alarm:new`、`alarm:resolved`、`device:status`，重连首帧附带 `alarm:snapshot`。

配置管理：通过 `GET /api/config`、`POST /api/config/devices|templates|templates/{id}/points` 及对应 `DELETE` 维护设备/模板/测点，遵循 `configs/points.schema.json` 严格校验；非法配置被拒绝且不影响当前生效配置。每次变更生成 `config_versions` 版本，可用 `GET /api/config/export?version=N` 导出。`POST /api/config/reload` 通过 `{prefix}/config/reload` 通知采集器加载 `configs/points.active.json`，采集器校验通过后切换点表（保留 seq）并回发 `{prefix}/config/status`（`applied`/`rejected`），结果可在 `GET /api/config/reload/status` 查询。

### 5.4 Vue 3 前端

要求 Node.js 20.19 或更高版本：

```bash
npm ci --prefix src/frontend
npm run type-check --prefix src/frontend
npm run build --prefix src/frontend
```

前端构建产物位于 `src/frontend/dist`。开发模式：

```bash
npm run dev --prefix src/frontend
```

开发服务器默认监听 `http://127.0.0.1:5173`，并将 `/api` 和 `/ws` 代理到 `127.0.0.1:8000`。

### 5.5 Modbus TCP 模拟器（无需真实硬件）

模拟器使用 Python 标准库实现 Modbus TCP FC03/FC04 服务（无新增第三方依赖），默认监听 `127.0.0.1:5020`，与 `configs/points.example.json` 的两台虚拟设备对应：`slave_id=1` 温湿度（FC03，地址 0/1）、`slave_id=2` 电表（FC04，float32 地址 16、32）。支持固定值、渐变值（ramp）、正弦波（sine）、噪声（noise）信号源。

配置文件：`configs/simulator.example.json`（复制为 `configs/simulator.json` 后按需要修改；普通 `configs/*.json` 已被 Git 忽略）。

启动（在仓库根目录执行）：

```bash
# Linux
PYTHONPATH=src python3 -m simulator --config configs/simulator.example.json

# Windows（使用项目虚拟环境）
set PYTHONPATH=src && .venv\Scripts\python.exe -m simulator --config configs/simulator.example.json
```

此时采集器仍走真实 FC03/04 链路，无需改动采集器代码。遥测 Topic 前缀按 `docs/message-contract.md` 统一为 `dc/site01/mm01`，后端启动时也需设置相同前缀：

```bash
export IOT_MQTT_TOPIC_PREFIX=dc/site01/mm01
./build/linux/src/collector/iot-collector \
  --config configs/points.example.json \
  --broker tcp://127.0.0.1:1883 \
  --prefix dc/site01/mm01
```

故障注入（运行时通过本地 HTTP 控制接口，默认 `127.0.0.1:15020`，仅限本机 Demo）：

```bash
# 查看模拟器状态与当前故障
curl http://127.0.0.1:15020/status

# 断线（采集器读取失败 → quality=bad / 离线）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"disconnect","enabled":true}'

# 响应超时（delay_ms 大于采集器 timeout_ms）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"timeout","enabled":true,"delay_ms":3000}'

# 非法地址异常（Modbus 异常码 0x02）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"illegal_address","enabled":true}'

# 异常值（越限/坏值，用于驱动告警）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"invalid_value","enabled":true,"fc":3,"addr":0,"value":32767}'

# 清除单个故障或全部故障
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"timeout","enabled":false}'
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"clear":true}'
```

启动时也可在模拟器配置中设置 `startup_faults` 数组自动注入故障；`--no-control` 可关闭控制接口。

模拟器自动化测试（仅标准库 unittest）：

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

### 5.6 官网独立静态模拟 Demo

`src/frontend/demo/` 是面向官网「工业物联网」板块的独立静态演示页，复用 2D/3D 组件与告警列表，但数据完全由本地 `DemoSimulator` 生成：不连接 FastAPI/MQTT/真实设备，不请求 `/api` 或 `/ws`，不使用任何厂商 Logo，也不要求官网跨域访问后端。资源路径使用相对路径（`base: './'`），全部依赖本地打包，无外部 CDN。

构建（生成静态产物 `src/frontend/dist-demo`，仅生成与验证构建产物，不主动发布到官网）：

```bash
npm run type-check --prefix src/frontend
npm run build:demo --prefix src/frontend
```

官网可通过 iframe 嵌入（示例，`loading="lazy"` 并限定高度）：

```html
<iframe src="/iot-demo/" title="微模块物联网监控演示" loading="lazy"
        style="width:100%;height:520px;border:0" allowfullscreen></iframe>
```

### 5.7 本地一键启动（模拟数据全链路，Linux）

前置条件：已按第 4.2 节编译出 `build/linux/src/collector/iot-collector`、创建 `.venv` 并安装 `requirements.txt`、按第 5.4 节构建出 `src/frontend/dist`（可选 `dist-demo`）、系统已安装 `mosquitto`。

```bash
bash deploy/start.sh    # 启动模拟器 → 采集器 → Mosquitto → 后端与前端
bash deploy/stop.sh     # 停止上述全部组件
```

脚本全部监听 `127.0.0.1`，默认端口：Mosquitto `1883`、Modbus TCP 模拟器 `5020`、故障控制 `15020`、后端与前端 `8010`。后端在检测到前端构建产物时设置 `IOT_FRONTEND_DIST` / `IOT_DEMO_DIST` 同源托管静态页面，因此 `/api` 与 `/ws` 无需额外代理，也不会改动本机已有 nginx 或占用 80/443/8000 端口。访问入口：

| 地址 | 说明 |
| --- | --- |
| `http://127.0.0.1:8010/` | Vue 3 监控前端（连接真实后端遥测与告警） |
| `http://127.0.0.1:8010/demo/` | 官网独立静态模拟 Demo（若已构建 `dist-demo`） |
| `http://127.0.0.1:8010/api/health` | 后端健康检查 |
| `http://127.0.0.1:8010/api/devices` | 设备实时快照 |
| `http://127.0.0.1:15020/status` | 模拟器状态与故障注入接口 |

可用环境变量覆盖端口、前缀、点表与数据库：`IOT_MQTT_PORT`、`IOT_MODBUS_PORT`、`IOT_SIM_CONTROL_PORT`、`IOT_HTTP_PORT`、`IOT_MQTT_TOPIC_PREFIX`、`IOT_POINTS_CONFIG`、`IOT_SIMULATOR_CONFIG`、`IOT_DATABASE_URL`。运行日志与 pid 位于 `deploy/logs/`、`deploy/run/`，SQLite 数据位于 `deploy/iot.db`（均被 Git 忽略）。此方式仅供本机联调，不含生产部署、鉴权与公网暴露。

## 6. Windows 构建

虽然目标部署环境是 Linux，CMake 构建仍保留 Windows 兼容性。安装 Visual Studio 2022 的“使用 C++ 的桌面开发”工作负载后，可在开发者命令行执行：

```bat
cmake --preset msvc
cmake --build --preset msvc
```

也可以使用 `default` Ninja 预设，但需自行准备 C 编译器和 Ninja。

## 7. 当前验证状态

- 前端在 CentOS Stream 9 / Node 22.23.5 上已通过 `npm run type-check --prefix src/frontend`、`npm run build --prefix src/frontend` 与 `npm run build:demo --prefix src/frontend`（生成 `src/frontend/dist` 与 `src/frontend/dist-demo`）。
- 后端已通过 HTTP 测试客户端检查 `/`、`/api/health`、`/api/devices`、`/api/history`、`/api/alarms` 和配置管理接口。
- 采集器已在 CentOS Stream 9（GCC 11.5 / CMake 3.31.8 / Ninja 1.10.2）按第 4.2 节命令完成 Linux 实机编译，生成 `build/linux/src/collector/iot-collector`。
- Modbus TCP 模拟器、后端持久化、告警闭环与配置管理已通过 25 项自动化测试（FC03/04、字序换算、故障注入、控制接口、`(device_id, seq)` 幂等与乱序、SQLite 重启持久化、历史查询与降采样、LWT 离线扩散、告警去抖/恢复/抑制/确认/静默/备注/重启保留、配置 CRUD/严格校验/版本导出/重载反馈、HTTP 接口）。
- 已完成端到端联调：模拟器 → 采集器（真实 FC03/04）→ Mosquitto → 后端 → 历史落盘与告警；注入 `invalid_value` 故障后后端产生 `MM01-TH-01:temperature:high` 告警。
- `deploy/start.sh` / `deploy/stop.sh` 已在 CentOS Stream 9 上验证：后台前端 `/`、静态演示 `/demo/`、静态资源、`/api/health`、`/api/devices`、`/api/history`、`/api/alarms`、`/docs` 与故障注入均正常，停止后立即重启无端口冲突。
- 当前阶段不包含生产部署、公网发布、鉴权与完整安全加固（对应阶段 7）。
- 部署与运行说明（环境依赖、构建、一键启动、分步启动、模拟设备/参数集与故障注入、实机验证与生产部署要点）见 `docs/deployment.md`。
- 阶段 0 的环境核查、已验证结果、未验证项与基线问题记录见 `docs/phase0-baseline.md`；消息契约、数据库模型与告警状态机草案见 `docs/message-contract.md`、`docs/database-model.md`、`docs/alarm-state-machine.md`。

## 8. 许可证

项目主体采用 Apache License 2.0，见 `LICENSE`。内置第三方库保留各自许可证和声明：

- libmodbus：LGPL-2.1-or-later。
- Eclipse Paho MQTT C：EPL-2.0 / EDL-1.0。
- cJSON：MIT。

修改或再发布时，请同时遵守各组件的许可证要求。
