"""Modbus TCP 模拟器自动化测试（仅标准库 unittest，无第三方依赖）。

运行：
    .venv/Scripts/python.exe -m unittest discover -s tests -v
"""

from __future__ import annotations

import json
import random
import socket
import struct
import sys
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from simulator import ModbusSimulator, load_config  # noqa: E402
from simulator.modbus_server import evaluate_signal  # noqa: E402


def request(host: str, port: int, unit_id: int, fc: int, addr: int, count: int,
            timeout: float = 2.0) -> bytes:
    """发送一个 Modbus TCP 读请求并返回完整响应帧。"""
    tx_id = 1
    pdu = struct.pack(">BHH", fc, addr, count)
    mbap = struct.pack(">HHHB", tx_id, 0, len(pdu) + 1, unit_id)
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(mbap + pdu)
        header = recv_exact(sock, 7)
        if header is None:
            raise ConnectionError("connection closed by server")
        _tx, proto, length, _unit = struct.unpack(">HHHB", header)
        assert proto == 0
        body = recv_exact(sock, length - 1)
        if body is None:
            raise ConnectionError("connection closed by server")
        return body


def recv_exact(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


class SimulatorTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.config = load_config(str(ROOT / "configs" / "simulator.example.json"))
        cls.config["host"] = "127.0.0.1"
        cls.config["port"] = 0
        cls.config["control_port"] = 0
        cls.sim = ModbusSimulator(cls.config)
        cls.sim.start(background=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.sim.stop()

    def setUp(self) -> None:
        self.sim.apply_fault({"clear": True})

    def test_fc03_temperature_and_humidity(self) -> None:
        body = request("127.0.0.1", self.sim.port, 1, 3, 0, 2)
        self.assertEqual(body[0], 3)
        self.assertEqual(body[1], 4)
        temp_raw, hum_raw = struct.unpack(">HH", body[2:6])
        temp = temp_raw if temp_raw < 32768 else temp_raw - 65536
        self.assertAlmostEqual(temp * 0.1, 23.5, delta=4.0)
        self.assertAlmostEqual(hum_raw * 0.1, 48.0, delta=25.0)

    def test_fc04_float32_registers(self) -> None:
        body = request("127.0.0.1", self.sim.port, 2, 4, 16, 2)
        self.assertEqual(body[0], 4)
        self.assertEqual(body[1], 4)
        voltage = struct.unpack(">f", body[2:6])[0]
        self.assertAlmostEqual(voltage, 220.0, delta=6.0)
        body = request("127.0.0.1", self.sim.port, 2, 4, 32, 2)
        power = struct.unpack(">f", body[2:6])[0]
        self.assertAlmostEqual(power, 28.5, delta=1.0)

    def test_unknown_slave_returns_gateway_exception(self) -> None:
        body = request("127.0.0.1", self.sim.port, 99, 3, 0, 1)
        self.assertEqual(body, struct.pack(">BB", 0x83, 0x0A))

    def test_invalid_address_returns_exception(self) -> None:
        body = request("127.0.0.1", self.sim.port, 1, 3, 100, 1)
        self.assertEqual(body, struct.pack(">BB", 0x83, 0x02))

    def test_illegal_address_fault(self) -> None:
        self.sim.apply_fault({"slave_id": 1, "fault": "illegal_address", "enabled": True})
        body = request("127.0.0.1", self.sim.port, 1, 3, 0, 1)
        self.assertEqual(body, struct.pack(">BB", 0x83, 0x02))
        # 不影响其他从站
        body = request("127.0.0.1", self.sim.port, 2, 4, 16, 2)
        self.assertEqual(body[0], 4)

    def test_disconnect_fault_closes_connection(self) -> None:
        self.sim.apply_fault({"slave_id": 1, "fault": "disconnect", "enabled": True})
        with self.assertRaises(ConnectionError):
            request("127.0.0.1", self.sim.port, 1, 3, 0, 1, timeout=1.0)
        self.sim.apply_fault({"slave_id": 1, "fault": "disconnect", "enabled": False})
        self.assertEqual(request("127.0.0.1", self.sim.port, 1, 3, 0, 1)[0], 3)

    def test_timeout_fault_delays_response(self) -> None:
        self.sim.apply_fault({"slave_id": 1, "fault": "timeout", "enabled": True, "delay_ms": 400})
        with self.assertRaises(socket.timeout):
            request("127.0.0.1", self.sim.port, 1, 3, 0, 1, timeout=0.1)
        self.assertEqual(request("127.0.0.1", self.sim.port, 1, 3, 0, 1, timeout=2.0)[0], 3)

    def test_invalid_value_fault_overrides_register(self) -> None:
        self.sim.apply_fault({"slave_id": 1, "fault": "invalid_value", "enabled": True,
                              "fc": 3, "addr": 0, "value": 32767})
        body = request("127.0.0.1", self.sim.port, 1, 3, 0, 1)
        self.assertEqual(struct.unpack(">H", body[2:4])[0], 32767)

    def test_control_http_api(self) -> None:
        base = f"http://127.0.0.1:{self.sim.control_port}"
        with urllib.request.urlopen(f"{base}/status", timeout=2) as resp:
            status = json.load(resp)
        self.assertTrue(status["running"])
        self.assertEqual(len(status["devices"]), 2)
        payload = json.dumps({"slave_id": 2, "fault": "illegal_address", "enabled": True}).encode()
        req = urllib.request.Request(f"{base}/faults", data=payload, method="POST",
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=2) as resp:
            self.assertTrue(json.load(resp)["enabled"])
        self.assertEqual(request("127.0.0.1", self.sim.port, 2, 4, 16, 2),
                         struct.pack(">BB", 0x84, 0x02))


class SignalTest(unittest.TestCase):
    def test_constant_ramp_sine_noise(self) -> None:
        rng = random.Random(1)
        self.assertEqual(evaluate_signal({"kind": "constant", "base": 5}, 10, rng), 5)
        ramp = evaluate_signal({"kind": "ramp", "base": 20, "slope": 1, "min": 20, "max": 30}, 3, rng)
        self.assertAlmostEqual(ramp, 23)
        sine = evaluate_signal({"kind": "sine", "base": 20, "amplitude": 2, "period_s": 10}, 2.5, rng)
        self.assertAlmostEqual(sine, 22)
        noise = evaluate_signal({"kind": "noise", "base": 20, "amplitude": 1}, 0, rng)
        self.assertGreaterEqual(noise, 19)
        self.assertLessEqual(noise, 21)


if __name__ == "__main__":
    unittest.main()
