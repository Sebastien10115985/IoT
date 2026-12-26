"""Modbus TCP 模拟器核心：FC03/FC04、多种信号源与故障注入。

协议细节（Modbus Application Protocol V1.1b3）：
    MBAP = tx_id(2) + proto_id(2)=0 + length(2) + unit_id(1)
    PDU  = fc(1) + payload
    FC03/04 请求: start_addr(2) + quantity(2)
    FC03/04 响应: fc(1) + byte_count(1) + register_words(byte_count)
    异常响应:     (fc | 0x80)(1) + exception_code(1)

仅使用 Python 标准库，避免为 Demo 引入需要锁版本的第三方依赖。
"""

from __future__ import annotations

import json
import math
import random
import socket
import struct
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

EXC_ILLEGAL_DATA_ADDRESS = 0x02
EXC_ILLEGAL_DATA_VALUE = 0x03
EXC_GATEWAY_PATH_UNAVAILABLE = 0x0A

SIGNAL_KINDS = ("constant", "ramp", "sine", "noise")
FAULT_KINDS = ("disconnect", "timeout", "illegal_address", "invalid_value")


def _words_from_value(value: float, dtype: str, scale: float) -> list[int]:
    """把工程量按 scale 还原为原始寄存器字（大端 16 位数组）。"""
    raw = value / scale if scale else value
    if dtype == "int16":
        return [int(max(-32768, min(32767, round(raw)))) & 0xFFFF]
    if dtype == "uint16":
        return [int(max(0, min(65535, round(raw)))) & 0xFFFF]
    packed: bytes
    if dtype == "int32":
        packed = struct.pack(">i", int(max(-2147483648, min(2147483647, round(raw)))))
    elif dtype == "uint32":
        packed = struct.pack(">I", int(max(0, min(4294967295, round(raw)))))
    elif dtype == "float32":
        packed = struct.pack(">f", float(raw))
    else:
        raise ValueError(f"unsupported dtype: {dtype}")
    return [word for word in struct.unpack(f">{len(packed) // 2}H", packed)]


def evaluate_signal(spec: dict[str, Any], elapsed_s: float, rng: random.Random) -> float:
    """按信号配置生成当前时刻的工程量。"""
    kind = spec.get("kind", "constant")
    base = float(spec.get("base", 0.0))
    if kind == "constant":
        value = base
    elif kind == "ramp":
        slope = float(spec.get("slope", 1.0))
        low = float(spec.get("min", base))
        high = float(spec.get("max", base + 10.0))
        span = max(1e-9, high - low)
        # 三角波：到上限后反向，避免长时间运行后数值溢出
        pos = (base - low + slope * elapsed_s) % (2 * span)
        value = low + (pos if pos <= span else 2 * span - pos)
    elif kind == "sine":
        amplitude = float(spec.get("amplitude", 1.0))
        period = max(1e-3, float(spec.get("period_s", 60.0)))
        phase = float(spec.get("phase", 0.0))
        value = base + amplitude * math.sin(2 * math.pi * elapsed_s / period + phase)
    elif kind == "noise":
        amplitude = float(spec.get("amplitude", 1.0))
        value = base + rng.uniform(-amplitude, amplitude)
    else:
        raise ValueError(f"unsupported signal kind: {kind}")

    jitter = float(spec.get("noise", 0.0))
    if jitter > 0:
        value += rng.uniform(-jitter, jitter)
    return value


class SimulatedDevice:
    """一个从站设备：维护 FC03/FC04 寄存器表与可注入故障。"""

    def __init__(self, cfg: dict[str, Any], started_at: float, seed: int) -> None:
        self.slave_id = int(cfg["slave_id"])
        self.device_id = str(cfg.get("device_id", f"SIM-{self.slave_id}"))
        self.started_at = started_at
        self.rng = random.Random(seed + self.slave_id)
        self.point_specs = list(cfg.get("registers", []))
        self._registers: dict[tuple[int, int], int] = {}
        self.faults: dict[str, dict[str, Any]] = {}
        self.refresh(started_at)

    def refresh(self, now: float) -> None:
        elapsed = now - self.started_at
        regs: dict[tuple[int, int], int] = {}
        for point in self.point_specs:
            fc = int(point.get("fc", 3))
            addr = int(point["addr"])
            dtype = str(point.get("type", "uint16"))
            scale = float(point.get("scale", 1.0))
            signal = point.get("signal", {"kind": "constant", "base": 0.0})
            value = evaluate_signal(signal, elapsed, self.rng)
            words = _words_from_value(value, dtype, scale)
            for offset, word in enumerate(words):
                regs[(fc, addr + offset)] = word
        invalid = self.faults.get("invalid_value")
        if invalid is not None:
            from_addr = int(invalid.get("addr", 0))
            to_addr = int(invalid.get("addr_to", from_addr + int(invalid.get("count", 1)) - 1))
            fc_filter = invalid.get("fc")
            override = invalid.get("value")
            for (fc, addr), old in list(regs.items()):
                if fc_filter is not None and fc != int(fc_filter):
                    continue
                if from_addr <= addr <= to_addr:
                    if override is None:
                        regs[(fc, addr)] = 0x7FFF if (old & 0x8000) == 0 else 0x8001
                    else:
                        regs[(fc, addr)] = int(override) & 0xFFFF
        self._registers = regs

    def read_words(self, fc: int, addr: int, count: int) -> list[int] | None:
        words = [self._registers.get((fc, addr + i)) for i in range(count)]
        if any(word is None for word in words):
            return None
        return [int(word) for word in words]  # type: ignore[arg-type]


class ModbusSimulator:
    """多线程 Modbus TCP 服务器 + 可选本地 HTTP 故障控制接口。"""

    def __init__(self, config: dict[str, Any]) -> None:
        self.host = str(config.get("host", "127.0.0.1"))
        self.port = int(config.get("port", 5020))
        self.control_host = str(config.get("control_host", "127.0.0.1"))
        self.control_port = int(config.get("control_port", 15020))
        self.enable_control = bool(config.get("enable_control", True))
        self.seed = int(config.get("seed", 20261226))
        self.started_at = time.monotonic()
        self.devices = {
            dev.slave_id: dev
            for dev in (
                SimulatedDevice(cfg, self.started_at, self.seed)
                for cfg in config.get("devices", [])
            )
        }
        self._lock = threading.RLock()
        self._server: socket.socket | None = None
        self._control: ThreadingHTTPServer | None = None
        self._running = False
        self._threads: list[threading.Thread] = []
        for fault in config.get("startup_faults", []):
            self.apply_fault(fault)

    @property
    def running(self) -> bool:
        return self._running

    def start(self, background: bool = False) -> None:
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((self.host, self.port))
        self.port = self._server.getsockname()[1]
        self._server.listen(16)
        self._server.settimeout(0.5)
        self._running = True

        if self.enable_control:
            self._start_control()

        if background:
            t = threading.Thread(target=self.serve_forever, name="modbus-sim", daemon=True)
            t.start()
            self._threads.append(t)
        else:
            self.serve_forever()

    def _start_control(self) -> None:
        sim = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, fmt: str, *args: Any) -> None:
                return

            def _send(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/status":
                    self._send(200, sim.status())
                elif self.path == "/faults":
                    self._send(200, {"faults": sim.list_faults()})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self) -> None:
                if self.path != "/faults":
                    self._send(404, {"error": "not found"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    data = json.loads(self.rfile.read(length).decode("utf-8"))
                    result = sim.apply_fault(data)
                except (ValueError, KeyError, json.JSONDecodeError) as exc:
                    self._send(400, {"error": str(exc)})
                    return
                self._send(200, result)

        self._control = ThreadingHTTPServer((self.control_host, self.control_port), Handler)
        self.control_port = self._control.server_address[1]
        t = threading.Thread(target=self._control.serve_forever, name="modbus-control", daemon=True)
        t.start()
        self._threads.append(t)

    def stop(self) -> None:
        self._running = False
        if self._control:
            self._control.shutdown()
            self._control.server_close()
            self._control = None
        if self._server:
            self._server.close()
            self._server = None
        for t in self._threads:
            t.join(timeout=2.0)
        self._threads.clear()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "host": self.host,
                "port": self.port,
                "devices": [
                    {"slave_id": d.slave_id, "device_id": d.device_id}
                    for d in self.devices.values()
                ],
                "faults": self.list_faults(),
            }

    def list_faults(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {"slave_id": sid, **fault}
                for sid, dev in self.devices.items()
                for fault in dev.faults.values()
            ]

    def apply_fault(self, spec: dict[str, Any]) -> dict[str, Any]:
        """运行时注入/清除故障。

        {"slave_id": 1, "fault": "timeout", "enabled": true, "delay_ms": 3000}
        {"slave_id": 1, "fault": "timeout", "enabled": false}
        {"clear": true} 清除全部故障。
        """
        with self._lock:
            if spec.get("clear"):
                for dev in self.devices.values():
                    dev.faults.clear()
                return {"cleared": True}
            slave_id = int(spec["slave_id"])
            if slave_id not in self.devices:
                raise ValueError(f"unknown slave_id: {slave_id}")
            kind = str(spec["fault"])
            if kind not in FAULT_KINDS:
                raise ValueError(f"unknown fault kind: {kind}")
            dev = self.devices[slave_id]
            if not spec.get("enabled", True):
                dev.faults.pop(kind, None)
                return {"slave_id": slave_id, "fault": kind, "enabled": False}
            fault = {k: v for k, v in spec.items() if k not in ("slave_id", "fault", "enabled")}
            dev.faults[kind] = fault
            return {"slave_id": slave_id, "fault": kind, "enabled": True, **fault}

    def serve_forever(self) -> None:
        assert self._server is not None
        while self._running:
            try:
                conn, _addr = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle_connection, args=(conn,), daemon=True)
            t.start()

    def _handle_connection(self, conn: socket.socket) -> None:
        conn.settimeout(10.0)
        with conn:
            while self._running:
                try:
                    header = self._recv_exact(conn, 7)
                except (socket.timeout, ConnectionError, OSError):
                    return
                if header is None:
                    return
                tx_id, proto_id, length, unit_id = struct.unpack(">HHHB", header)
                if proto_id != 0 or length < 2:
                    return
                pdu = self._recv_exact(conn, length - 1)
                if pdu is None:
                    return
                try:
                    response = self._handle_request(unit_id, pdu)
                except OSError:
                    return
                if response is None:  # disconnect 故障：直接关闭连接
                    return
                mbap = struct.pack(">HHHB", tx_id, 0, len(response) + 1, unit_id)
                try:
                    conn.sendall(mbap + response)
                except OSError:
                    return

    @staticmethod
    def _recv_exact(conn: socket.socket, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = conn.recv(n - len(buf))
            except socket.timeout:
                return None
            if not chunk:
                return None
            buf.extend(chunk)
        return bytes(buf)

    def _handle_request(self, unit_id: int, pdu: bytes) -> bytes | None:
        now = time.monotonic()
        with self._lock:
            dev = self.devices.get(unit_id)
            if dev is None:
                return self._exception(pdu[0], EXC_GATEWAY_PATH_UNAVAILABLE)
            dev.refresh(now)
            faults = dict(dev.faults)

        disconn = faults.get("disconnect")
        if disconn is not None and self._match_range(disconn, pdu):
            return None
        timeout = faults.get("timeout")
        if timeout is not None and self._match_range(timeout, pdu):
            time.sleep(float(timeout.get("delay_ms", 3000)) / 1000.0)

        fc = pdu[0]
        if fc not in (3, 4) or len(pdu) < 5:
            return self._exception(fc, EXC_ILLEGAL_DATA_VALUE)
        addr, count = struct.unpack(">HH", pdu[1:5])
        if count < 1 or count > 125 or addr + count > 65536:
            return self._exception(fc, EXC_ILLEGAL_DATA_VALUE)
        illegal = faults.get("illegal_address")
        if illegal is not None and self._match_range(illegal, pdu):
            return self._exception(fc, EXC_ILLEGAL_DATA_ADDRESS)

        with self._lock:
            words = dev.read_words(fc, addr, count)
        if words is None:
            return self._exception(fc, EXC_ILLEGAL_DATA_ADDRESS)
        body = struct.pack(f">{len(words)}H", *words)
        return struct.pack(">BB", fc, len(body)) + body

    @staticmethod
    def _match_range(fault: dict[str, Any], pdu: bytes) -> bool:
        if "fc" in fault and int(fault["fc"]) != pdu[0]:
            return False
        if len(pdu) >= 5 and ("addr" in fault or "addr_to" in fault):
            addr, count = struct.unpack(">HH", pdu[1:5])
            start = int(fault.get("addr", 0))
            end = int(fault.get("addr_to", start + int(fault.get("count", 1)) - 1))
            return not (addr + count - 1 < start or addr > end)
        return True

    @staticmethod
    def _exception(fc: int, code: int) -> bytes:
        return struct.pack(">BB", fc | 0x80, code)


def load_config(path: str) -> dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        cfg = json.load(fh)
    if not isinstance(cfg, dict) or not cfg.get("devices"):
        raise ValueError("simulator config must contain a non-empty 'devices' list")
    for dev in cfg["devices"]:
        if "slave_id" not in dev:
            raise ValueError("each device requires 'slave_id'")
        for point in dev.get("registers", []):
            if "addr" not in point:
                raise ValueError("each register requires 'addr'")
    return cfg
