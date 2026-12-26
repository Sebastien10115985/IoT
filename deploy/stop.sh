#!/usr/bin/env bash
# 停止 deploy/start.sh 启动的全部组件，并等待进程真正退出以释放端口
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
RUN="$ROOT/deploy/run"

for name in backend collector simulator mosquitto; do
  pidfile="$RUN/$name.pid"
  if [ -f "$pidfile" ]; then
    pid="$(cat "$pidfile")"
    if kill -0 "$pid" 2>/dev/null; then
      kill "$pid" 2>/dev/null || true
      for _ in $(seq 1 50); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 0.1
      done
      if kill -0 "$pid" 2>/dev/null; then
        kill -9 "$pid" 2>/dev/null || true
        echo "[kill] $name pid=$pid"
      else
        echo "[stop] $name pid=$pid"
      fi
    fi
    rm -f "$pidfile"
  fi
done
