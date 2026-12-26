"""Modbus TCP 模拟器命令行入口。

用法：
    python -m simulator --config configs/simulator.example.json

无需从工作区外下载任何依赖；仅使用 Python 标准库。
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys

from .modbus_server import ModbusSimulator, load_config

log = logging.getLogger("simulator")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Modbus TCP 模拟器（FC03/FC04 + 故障注入）")
    parser.add_argument("--config", default="configs/simulator.example.json", help="模拟器 JSON 配置路径")
    parser.add_argument("--host", help="覆盖监听地址")
    parser.add_argument("--port", type=int, help="覆盖监听端口")
    parser.add_argument("--no-control", action="store_true", help="禁用本地 HTTP 故障控制接口")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    cfg = load_config(args.config)
    if args.host:
        cfg["host"] = args.host
    if args.port is not None:
        cfg["port"] = args.port
    if args.no_control:
        cfg["enable_control"] = False

    sim = ModbusSimulator(cfg)
    signal.signal(signal.SIGINT, lambda *_: sim.stop())
    signal.signal(signal.SIGTERM, lambda *_: sim.stop())

    log.info("Modbus TCP simulator listening on %s:%s", sim.host, sim.port)
    if sim.enable_control:
        log.info("Fault control API: http://%s:%s/status | POST /faults", sim.control_host, sim.control_port)
    for dev in sim.devices.values():
        log.info("  slave_id=%s device_id=%s", dev.slave_id, dev.device_id)
    try:
        sim.start()
    except OSError as exc:
        log.error("failed to start simulator: %s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
