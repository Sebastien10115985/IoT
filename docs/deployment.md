# 部署与运行指南（Linux 本地 Demo）

本文汇总在 Linux 服务器上构建、启动与验证 IoT 微模块监控全链路的操作步骤，覆盖「模拟器 → 采集器 → Mosquitto → 后端 → 前端」以及模拟设备/参数集导入与故障注入。当前为**本机联调 Demo 阶段**：所有组件仅监听 `127.0.0.1`，不含生产部署、鉴权、公网发布与高可用（对应阶段 7）。

记录日期：2026-12-26；验证主机：CentOS Stream 9（2 vCPU / 3.6 GiB RAM），代码位于 `/kwg/iot`，提交 `a011a1f`。

## 1. 前置依赖与已验证版本

| 组件 | 要求 | 本机已验证版本 |
| --- | --- | --- |
| 编译器 / 构建 | GCC、CMake、Ninja | GCC 11.5.0、CMake 3.31.8、Ninja 1.10.2 |
| Python | 3.14+（后端与模拟器） | Python 3.14.4，虚拟环境 `.venv` |
| Node.js | ≥ 20.19（前端构建） | Node v22.23.5、npm 10.9.9 |
| MQTT Broker | Eclipse Mosquitto 2.x | Mosquitto 2.0.23 |
| OpenSSL | 默认 TLS 构建关闭，可选 | 系统 OpenSSL |

首次部署需安装 pip/npm 依赖（`requirements.txt` 与 `src/frontend/package-lock.json` 固定版本），仓库内置 C 源码不等于完全离线构建：

```bash
cd /kwg/iot
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
npm ci --prefix src/frontend
```

## 2. 构建产物

采集器（Linux，默认使用内置第三方源码，不修改第三方库）：

```bash
cd /kwg/iot
cmake -S . -B build/linux -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DIOT_DEPS_MODE=LOCAL \
  -DIOT_COLLECTOR_ENABLE_TLS=OFF
cmake --build build/linux --parallel
./build/linux/src/collector/iot-collector --help
```

生成 `build/linux/src/collector/iot-collector`。TLS 选项 `IOT_COLLECTOR_ENABLE_TLS=ON` 目前仅用于验证依赖构建，证书与 `MQTTAsync_connectOptions.ssl` 尚未实现，详见 README 第 4.3 节。

前端（构建产物供后端同源托管）：

```bash
npm run type-check --prefix src/frontend
npm run build --prefix src/frontend          # 生成 src/frontend/dist
npm run build:demo --prefix src/frontend     # 可选，生成 src/frontend/dist-demo
```

## 3. 一键启动与停止（推荐）

在仓库根目录执行：

```bash
bash deploy/start.sh    # 启动 模拟器 → 采集器 → Mosquitto → 后端 + 前端
bash deploy/stop.sh     # 停止全部组件并等待端口释放
```

`start.sh` 会把 Mosquitto 限制在 `127.0.0.1` 监听，并按顺序启动组件；若检测到 `src/frontend/dist/index.html`、`dist-demo/index.html`，则给后端设置 `IOT_FRONTEND_DIST` / `IOT_DEMO_DIST`，由后端同源托管静态页面，因此 `/api` 与 `/ws` 无需额外代理，也不改动本机已有 nginx。启动后等待 `/api/health` 就绪才返回；`stop.sh` 等待进程退出（超时则强杀）以避免立即重启时的端口冲突。重复执行 `start.sh` 会跳过已在运行的组件。

默认端口（全部仅 `127.0.0.1`，互不冲突）：

| 组件 | 端口 | 配置项 |
| --- | --- | --- |
| Mosquitto | 1883 | `IOT_MQTT_PORT` |
| Modbus TCP 模拟器 | 5020 | `IOT_MODBUS_PORT` |
| 模拟器故障控制 | 15020 | `IOT_SIM_CONTROL_PORT` |
| 后端与前端 | 8010 | `IOT_HTTP_PORT` |

访问入口：

| 地址 | 说明 |
| --- | --- |
| `http://127.0.0.1:8010/` | Vue 3 监控前端（真实后端遥测与告警） |
| `http://127.0.0.1:8010/demo/` | 官网独立静态模拟 Demo（若已构建 `dist-demo`） |
| `http://127.0.0.1:8010/api/health` | 后端健康检查 |
| `http://127.0.0.1:8010/api/devices` | 设备实时快照 |
| `http://127.0.0.1:8010/api/history?device_id=MM01-TH-01&key=temperature` | 历史曲线数据 |
| `http://127.0.0.1:8010/api/alarms` | 活动与历史告警 |
| `http://127.0.0.1:8010/docs` | FastAPI OpenAPI 文档 |
| `http://127.0.0.1:15020/status` | 模拟器状态与故障注入接口 |

可用环境变量覆盖默认配置：`IOT_MQTT_PORT`、`IOT_MODBUS_PORT`、`IOT_SIM_CONTROL_PORT`、`IOT_HTTP_PORT`、`IOT_MQTT_TOPIC_PREFIX`、`IOT_POINTS_CONFIG`、`IOT_SIMULATOR_CONFIG`、`IOT_DATABASE_URL`、`IOT_MQTT_USERNAME`、`IOT_MQTT_PASSWORD`。例如：

```bash
IOT_HTTP_PORT=8011 IOT_DATABASE_URL=sqlite:////kwg/iot/deploy/iot-test.db bash deploy/start.sh
```

运行日志与 pid 位于 `deploy/logs/`、`deploy/run/`，SQLite 数据库为 `deploy/iot.db`（均已被 `.gitignore` 忽略）。后端未设置 `IOT_FRONTEND_DIST` 时，`/` 仍返回纯 JSON，保持原行为。

## 4. 手动分步启动（定制或排障）

如需分别控制各进程，在仓库根目录按以下顺序启动（每个命令占一个终端；Topic 前缀必须一致）：

```bash
# 1) MQTT Broker（回环监听；生产认证配置见 configs/mosquitto.example.conf）
mosquitto -p 1883

# 2) Modbus TCP 模拟器（模拟设备寄存器）
PYTHONPATH=src .venv/bin/python -m simulator --config configs/simulator.example.json

# 3) 采集器（真实 FC03/04 读取，发布到 MQTT）
./build/linux/src/collector/iot-collector \
  --config configs/points.example.json \
  --broker tcp://127.0.0.1:1883 \
  --prefix dc/site01/mm01

# 4) 后端（同源托管前端时附加 IOT_FRONTEND_DIST / IOT_DEMO_DIST）
IOT_MQTT_TOPIC_PREFIX=dc/site01/mm01 \
IOT_DATABASE_URL=sqlite:////kwg/iot/deploy/iot.db \
IOT_FRONTEND_DIST=/kwg/iot/src/frontend/dist \
.venv/bin/python -m uvicorn app.main:app --app-dir src/backend \
  --host 127.0.0.1 --port 8010
```

开发模式前端热更新可用 `npm run dev --prefix src/frontend`（默认 `http://127.0.0.1:5173`）；`src/frontend/vite.config.ts` 中的 `/api`、`/ws` 代理默认指向 `127.0.0.1:8000`，若后端改用 8010 需同步修改 proxy 或改由 nginx 反向代理。

`iot-collector` 需要 Broker 与点表中 Modbus 从站可达：缺少任一项时会报连接失败或将遥测标记为 `bad`/离线，不会凭空生成数据。

## 5. 模拟设备、参数集与故障注入

无需真实硬件即可跑通整条链路。`configs/points.example.json` 定义两台虚拟设备；`configs/simulator.example.json` 以真实 Modbus TCP 协议（FC03/FC04）提供对应寄存器，采集器代码无需改动：

| 设备 | 模板 / 从站 | 测点（协议地址，0 基） |
| --- | --- | --- |
| `MM01-TH-01` | `ID1` / slave 1，2s 轮询 | `temperature` FC03 addr0 `int16` ×0.1（15~30）；`humidity` FC03 addr1 `uint16` ×0.1（20~80） |
| `MM01-METER-01` | `ID2` / slave 2，5s 轮询 | `voltage_a` FC04 addr16 count2 `float32` ABCD；`power_total` FC04 addr32 count2 `float32` ABCD（上限 45） |

后端首次启动时 `ConfigManager` 会从 `configs/points.example.json` 初始化数据库并写出 `configs/points.active.json`。运行期可通过配置管理接口导入/调整设备、模板与测点并热加载：

```bash
curl http://127.0.0.1:8010/api/config
curl -X POST http://127.0.0.1:8010/api/config/reload \
  -H 'Content-Type: application/json' -d '{"version": 1}'
curl "http://127.0.0.1:8010/api/config/export?version=1"
```

配置遵循 `configs/points.schema.json` 严格校验，每次变更生成 `config_versions` 版本，非法配置会被拒绝且不影响当前生效配置；采集器加载 `configs/points.active.json` 后回发 `{prefix}/config/status`（`applied`/`rejected`），结果可在 `GET /api/config/reload/status` 查询。

故障注入（仅本机 Demo 控制接口，`127.0.0.1:15020`）：

```bash
# 查看状态与当前故障
curl http://127.0.0.1:15020/status

# 断线（quality=bad / 离线）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"disconnect","enabled":true}'

# 响应超时（delay_ms 大于采集器 timeout_ms）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"timeout","enabled":true,"delay_ms":3000}'

# 非法地址异常（Modbus 异常码 0x02）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"illegal_address","enabled":true}'

# 异常值（越限/坏值，驱动告警）
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"invalid_value","enabled":true,"fc":3,"addr":0,"value":32767}'

# 清除单个故障或全部故障
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"slave_id":1,"fault":"timeout","enabled":false}'
curl -X POST http://127.0.0.1:15020/faults -H 'Content-Type: application/json' \
  -d '{"clear":true}'
```

启动时也可在模拟器配置中设置 `startup_faults` 自动注入故障，`--no-control` 关闭控制接口。告警阈值去抖默认 3 个周期（见 `configs/alarm_rules.example.json`），故注入越限值后需约 6~8 秒才会出现活动告警。

## 6. 实机验证结果

在 CentOS Stream 9 / `/kwg/iot` 上已验证：

- `deploy/start.sh` 后：`/api/health` 返回 `{"status":"ok","mqtt":"connected","devices":2,"ws_clients":0}`；两台设备 `quality=good` 且持续更新；`/`、`/demo/`、静态资源、`/docs` 均 200。
- 注入 `invalid_value`（32767）约 8 秒后，`/api/alarms` 产生 `MM01-TH-01:temperature:high warning active 3276.70 超过上限 30.0`；清除故障后告警恢复。
- `deploy/stop.sh` 后立即 `deploy/start.sh` 无端口冲突。
- 自动化测试：`.venv/bin/python -m unittest discover -s tests -v` → `Ran 25 tests ... OK`。
- 前端：`npm run type-check --prefix src/frontend`、`npm run build --prefix src/frontend`、`npm run build:demo --prefix src/frontend` 均通过。

## 7. 子域名部署（iot.yunchengsoft.cn）

当前服务运行在**海外节点**（`95.216.162.162`，Ubuntu 26.04 x86_64，1 核 / 927Mi，宝塔 + Python 3.14.4），国内腾讯云节点已停止 IoT 相关程序（其余站点与 `resource_alert` 不动）。`iot-collector`、模拟器、Mosquitto 与后端均只监听 `127.0.0.1`，**不需要新增云安全组规则**：公网只经 nginx 已放行的 `80/443` 进入，再由 nginx 在本机回环反代到 `127.0.0.1:8010`。

海外节点为 1 核 1G，不做编译，仅部署可运行产物到 `/opt/iot`：

| 路径 | 来源 |
| --- | --- |
| `/opt/iot/iot-collector` | 国内 CentOS Stream 9 编译的 x86-64 ELF 二进制（仅依赖 glibc，Ubuntu 26.04 直接运行） |
| `/opt/iot/backend/`、`simulator/`、`configs/`、`requirements.txt` | 后端与模拟器运行时代码 |
| `/opt/iot/dist/`、`dist-demo/` | 前端构建产物（海外不装 Node/npm） |
| `/opt/iot/.venv/` | Python 3.14.4 虚拟环境，安装 `requirements.txt` |
| `/opt/iot/start.sh`、`stop.sh` | 适配扁平目录的启停脚本；`/opt/iot/iot.db` 为 SQLite 数据 |

系统包仅需 `mosquitto`、`python3.14-venv`、`python3-pip`（`apt install`）。启动与停止：`/opt/iot/start.sh` / `/opt/iot/stop.sh`。

Ubuntu 的 AppArmor 限制 `mosquitto` 只能读取 `/etc/mosquitto/` 下的配置，且 apt 安装后会自动拉起系统 mosquitto 服务占用 `0.0.0.0:1883`。因此海外节点已 `systemctl disable mosquitto`，并由 `start.sh` 将仅回环监听配置写到 `/etc/mosquitto/iot.conf`（`user root`、`listener 1883 127.0.0.1`、`allow_anonymous true`、`persistence false`），再用 `mosquitto -c /etc/mosquitto/iot.conf` 启动。

**海外编译环境可行性（1 核 / 927Mi 内存 + 1G swap，Ubuntu 26.04）**：已实测可在海外节点从源码完整编译，无需依赖国内机器。`apt install cmake ninja-build gcc nodejs npm` 后 `npm install -g npm@10.9.9`（Ubuntu apt 自带 npm 9.2.0 与 lockfile v3 不兼容）。实测结果：

| 环节 | 命令 | 耗时 | 峰值内存 | 结果 |
| --- | --- | --- | --- | --- |
| 采集器 | `cmake -S . -B build/linux -G Ninja -DCMAKE_BUILD_TYPE=Release -DIOT_DEPS_MODE=LOCAL -DIOT_COLLECTOR_ENABLE_TLS=OFF && cmake --build build/linux --parallel 2` | 6.3s | 57MB | 通过（gcc 15.2 仅第三方库警告） |
| 前端依赖 | `npm ci --no-audit --no-fund` | 10s | 95MB | 通过 |
| 前端类型检查 | `npm run type-check` | 8.5s | 413MB | 通过 |
| 前端构建 | `npm run build` | — | 419MB | 通过 |

全程零 swap，1G 内存足够；编译期峰值内存约 420MB，与运行期（约 230MB）错开执行即可。因此国内腾讯云节点删除后，海外节点可独立承担编译与运行；如需原地重编译采集器，用上式生成的 `build/linux/src/collector/iot-collector` 替换 `/opt/iot/iot-collector` 并重启即可（注意采集器需与后端同前缀 `dc/site01/mm01`）。

站点配置文件（服务器本地，不入库）：

- `/www/server/panel/vhost/nginx/iot.yunchengsoft.cn.conf`：80 端口仅保留 `.well-known` 校验、其余 301 跳转 HTTPS；443 端口 `root` 指向 `/opt/iot/dist`，`location /api/` 与 `location /ws/` 反代到 `127.0.0.1:8010`（`/ws/` 配 `proxy_http_version 1.1`、`Upgrade`、`Connection "upgrade"`、`proxy_read_timeout 3600s`），`location /demo/` 以 `alias` 托管 `/opt/iot/dist-demo`，并拒绝敏感文件/目录访问；启用 HTTP/2、HTTP/3、HSTS。
- `/www/server/panel/vhost/nginx/well-known/iot.yunchengsoft.cn.conf`：证书续期 HTTP-01 校验占位。

前端使用相对路径 `/api` 与 `window.location.host`，因此**前端代码无需改动**；后端 `IOT_CORS_ORIGINS` 可设为 `https://iot.yunchengsoft.cn`（同源反代下不强制）。

前端展示覆盖两台模拟设备的全部测点：`MetricCards.vue` 顶部汇总平均温度、平均湿度、平均电压与总功率；3D 视图 `ModelManager.ts` 在每台机柜上方悬浮数字看板（温湿度一组、电表一组，随遥测实时重绘 CanvasTexture），`DashboardView.vue` 另附两组数值读数栏；测点中文名与单位统一由 `stores/telemetry.ts` 的 `POINT_META` 维护。官网静态演示 `dist-demo` 复用同一套指标卡与 3D 看板。

**DNS 与 SSL 证书**：DNS A 记录 `iot.yunchengsoft.cn → 95.216.162.162`；通配符证书 `*.yunchengsoft.cn`（Let's Encrypt，DNS 验证，有效期至 2027-03-18）从国内节点复制到海外 `/www/server/panel/vhost/cert/iot.yunchengsoft.cn/` 的 `fullchain.pem`、`privkey.pem`。

已验证：`http://iot.yunchengsoft.cn` 301 跳转 HTTPS，公网 `https://iot.yunchengsoft.cn` 返回 200，`/api/health`、`/api/devices`、`/demo/`、静态资源均 200，`/ws/telemetry` WSS 握手返回 101 并持续收到 `snapshot` 与 `telemetry_batch` 增量。

依赖说明：后端 uvicorn 需 `websockets`（已固定 `websockets==15.0.1` 于 `requirements.txt` 与 `src/backend/pyproject.toml`）才能处理 `/ws/telemetry` 升级请求，否则握手返回 404。

**管理接口 Basic 认证**：海外 nginx 已对 `/api/config`（全部方法，含设备/点表增删改、reload、导出）与 `/api/alarms` 的写方法（`limit_except GET HEAD OPTIONS`，即确认/静默/备注）加 HTTP Basic 认证，凭据文件 `/www/server/nginx/conf/.htpasswd_iot`（`root:www 640`，bcrypt）。前端展示所需的 GET `/api/alarms`、`/api/history`、`/api/devices`、`/api/health` 及 `/ws/telemetry` 保持公开；用户在前端点击告警「确认/静默/备注」时浏览器会弹出认证框。无凭据访问受保护接口返回 401。修改账号密码：`htpasswd -B /www/server/nginx/conf/.htpasswd_iot <用户名>`。

认证仅拦截未授权访问/自动化扫描，不等同于完整安全体系（无细粒度角色、限流、审计日志；凭据依赖 HTTPS 加密传输）。Mosquitto 认证与 ACL、持久数据库、阶段 7 安全加固仍待后续处理。

## 8. 已知问题

- 采集器日志偶发 `[warn] publish failed: <device_id>`：`MQTTAsync_connect` 为异步调用，`iot_mqtt_publisher_connect` 返回时连接尚未建立，首个轮询样本可能先于 `on_connect` 回调发出（见 `src/collector/src/mqtt_publisher.c:146`、`src/collector/src/main.c:147`）。后续轮询自动成功，不影响数据链路；彻底消除可在连接函数中等待 `on_connect` 后再启动轮询（下一阶段小改动）。
- 采集器进程重启后 `seq` 从 1 重新计数，可能与后端 SQLite 持久化的 `last_seq` 冲突：后端 `store.py` 已通过 `ts > current.ts` 识别采集器重启并重置水印，同时 `telemetry` 表幂等键使用 `(device_id, key, ts)`（见 `db.py` 的 `_migrate_telemetry_unique_key`，旧库 `deploy/iot.db` 会在启动时自动迁移），避免 `seq` 复用导致历史落库 `IntegrityError` 回滚。这样前端在采集器/后端重启后仍能持续收到实时值与历史曲线。
