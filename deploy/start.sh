#!/usr/bin/env bash
# 启动 IoT 微模块监控 Demo 全链路（模拟设备数据）：
#   Modbus TCP 模拟器 → iot-collector → Mosquitto → FastAPI 后端 + 前端静态页面
# 所有组件仅监听本机回环地址，默认端口互不冲突：
#   Mosquitto 1883 / 模拟器 5020 / 模拟故障控制 15020 / 后端与前端 8010
# 后端在设置 IOT_FRONTEND_DIST / IOT_DEMO_DIST 时同源托管前端构建产物，
# 无需改动宝塔 nginx、无需占用 80/443/8000 端口，也不对外发布。
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
LOG="$ROOT/deploy/logs"
RUN="$ROOT/deploy/run"
mkdir -p "$LOG" "$RUN"

MQTT_PORT="${IOT_MQTT_PORT:-1883}"
MODBUS_PORT="${IOT_MODBUS_PORT:-5020}"
CONTROL_PORT="${IOT_SIM_CONTROL_PORT:-15020}"
HTTP_PORT="${IOT_HTTP_PORT:-8010}"
PREFIX="${IOT_MQTT_TOPIC_PREFIX:-dc/site01/mm01}"
POINTS="${IOT_POINTS_CONFIG:-configs/points.example.json}"
SIM_CONFIG="${IOT_SIMULATOR_CONFIG:-configs/simulator.example.json}"
DB_URL="${IOT_DATABASE_URL:-sqlite:///$ROOT/deploy/iot.db}"
PY="$ROOT/.venv/bin/python"

# 仅在回环地址监听 MQTT，避免 Demo 暴露到局域网/公网
cat > "$RUN/mosquitto.conf" <<EOF
listener $MQTT_PORT 127.0.0.1
allow_anonymous true
persistence false
EOF

# 允许通过环境变量覆盖模拟器控制端口（不改 example 配置时默认 15020）
SIM_ARGS=(--config "$SIM_CONFIG" --port "$MODBUS_PORT")
if [ "$CONTROL_PORT" != "15020" ]; then
  sed "s/\"control_port\": 15020/\"control_port\": $CONTROL_PORT/" "$SIM_CONFIG" > "$RUN/simulator.json"
  SIM_ARGS=(--config "$RUN/simulator.json" --port "$MODBUS_PORT")
fi

# 前端构建产物存在时由后端同源托管，/api 与 /ws 无需额外代理
FRONTEND_ARGS=()
if [ -f "$ROOT/src/frontend/dist/index.html" ]; then
  FRONTEND_ARGS+=(IOT_FRONTEND_DIST="$ROOT/src/frontend/dist")
fi
if [ -f "$ROOT/src/frontend/dist-demo/index.html" ]; then
  FRONTEND_ARGS+=(IOT_DEMO_DIST="$ROOT/src/frontend/dist-demo")
fi

start_one() {
  local name="$1"; shift
  if [ -f "$RUN/$name.pid" ] && kill -0 "$(cat "$RUN/$name.pid")" 2>/dev/null; then
    echo "[skip] $name already running (pid $(cat "$RUN/$name.pid"))"
    return
  fi
  nohup "$@" >"$LOG/$name.log" 2>&1 &
  echo $! > "$RUN/$name.pid"
  echo "[start] $name pid=$!"
}

start_one mosquitto mosquitto -c "$RUN/mosquitto.conf"
sleep 1
start_one simulator env PYTHONPATH="$ROOT/src" "$PY" -m simulator "${SIM_ARGS[@]}"
sleep 1
start_one collector "$ROOT/build/linux/src/collector/iot-collector" \
  --config "$POINTS" --broker "tcp://127.0.0.1:$MQTT_PORT" --prefix "$PREFIX"
start_one backend env IOT_MQTT_HOST=127.0.0.1 IOT_MQTT_PORT="$MQTT_PORT" \
  IOT_MQTT_TOPIC_PREFIX="$PREFIX" IOT_DATABASE_URL="$DB_URL" \
  "${FRONTEND_ARGS[@]+${FRONTEND_ARGS[@]}}" \
  "$PY" -m uvicorn app.main:app --app-dir src/backend --host 127.0.0.1 --port "$HTTP_PORT"

# 等待后端监听就绪，便于脚本返回后直接访问
if command -v curl >/dev/null 2>&1; then
  for _ in $(seq 1 40); do
    if curl -fsS "http://127.0.0.1:$HTTP_PORT/api/health" >/dev/null 2>&1; then break; fi
    sleep 0.2
  done
fi

echo "---"
echo "frontend: http://127.0.0.1:$HTTP_PORT/"
echo "demo:     http://127.0.0.1:$HTTP_PORT/demo/"
echo "backend:  http://127.0.0.1:$HTTP_PORT/api/health"
echo "devices:  http://127.0.0.1:$HTTP_PORT/api/devices"
echo "faults:   http://127.0.0.1:$CONTROL_PORT/status"
echo "logs:     $LOG"
