"""阶段 3：告警闭环自动化测试（去抖/恢复/抑制/持久化/REST）。

运行：
    .venv/Scripts/python.exe -m unittest discover -s tests -v
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "src" / "backend"
sys.path.insert(0, str(BACKEND))

from app.alarm_engine import AlarmConfig, AlarmEngine  # noqa: E402
from app.db import init_db, make_engine  # noqa: E402
from app.schemas import DeviceSnapshot  # noqa: E402
from app.store import TelemetryStore  # noqa: E402
from app.ws_hub import WebSocketHub  # noqa: E402


def drain(hub: WebSocketHub) -> list[dict]:
    """取出已入队的直接推送消息（无需真实 WebSocket 连接）。"""
    msgs = list(hub._pending_direct)
    hub._pending_direct.clear()
    return msgs


def snapshot(device_id: str, ts: int, values: dict, online: bool = True,
             quality: str = "good", template_id: str = "ID1") -> DeviceSnapshot:
    return DeviceSnapshot(device_id=device_id, template_id=template_id, ts=ts,
                          online=online, quality=quality, values=values)


class AlarmEngineTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_url = f"sqlite:///{Path(self.tmp.name) / 'alarms.db'}"
        self.engine = init_db(make_engine(self.db_url))
        self.store = TelemetryStore(self.engine)
        self.hub = WebSocketHub(batch_interval=1.0)
        self.cfg = AlarmConfig(
            debounce_periods=3, recover_periods=3,
            comm_lost_debounce_periods=2, comm_lost_recover_periods=2,
            hysteresis_ratio=0.02,
            rules=AlarmConfig.load().rules,
        )
        self.alarms = AlarmEngine(self.store, self.hub, self.cfg)
        self.t = 1000

    def tearDown(self) -> None:
        self.engine.dispose()
        self.tmp.cleanup()

    def tick(self, **kwargs) -> list[dict]:
        self.t += 1000
        self.alarms.evaluate(snapshot("MM01-TH-01", self.t, **kwargs), now_ms=self.t)
        return drain(self.hub)

    def test_debounce_recovery_and_duplicate_suppression(self) -> None:
        # 温度上限 30：连续 2 次越限不触发
        self.assertEqual(self.tick(values={"temperature": 32.0}), [])
        self.assertEqual(self.tick(values={"temperature": 32.5}), [])
        # 第 3 次触发且仅 1 条 alarm:new
        events = self.tick(values={"temperature": 33.0})
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "alarm:new")
        self.assertEqual(events[0]["alarm_id"], "MM01-TH-01:temperature:high")
        self.assertEqual(events[0]["level"], "warning")
        # 持续越限不产生重复告警
        self.assertEqual(self.tick(values={"temperature": 34.0}), [])
        self.assertEqual(len(self.alarms.list_alarms(state="active")), 1)

        # 连续 3 次正常后才恢复
        self.assertEqual(self.tick(values={"temperature": 25.0}), [])
        self.assertEqual(self.tick(values={"temperature": 25.0}), [])
        resolved = self.tick(values={"temperature": 25.0})
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0]["type"], "alarm:resolved")
        self.assertIsNotNone(resolved[0]["cleared_at"])
        self.assertEqual(len(self.alarms.list_alarms(state="active")), 0)
        self.assertEqual(len(self.alarms.list_alarms(state="cleared")), 1)

    def test_comm_lost_suppresses_secondary_alarms(self) -> None:
        # 越限持续 3 周期产生高温告警
        for _ in range(3):
            self.tick(values={"temperature": 33.0})
        # 设备离线（quality=bad）2 周期产生 comm_lost，且抑制阈值次生告警
        events = self.tick(values={"temperature": 40.0}, online=False, quality="bad")
        events += self.tick(values={"temperature": 40.0}, online=False, quality="bad")
        self.assertEqual([e["alarm_id"] for e in events if e["type"] == "alarm:new"],
                         ["MM01-TH-01:comm_lost"])
        # 只有通信中断告警更新，没有新阈值告警
        self.assertEqual(len(self.alarms.list_alarms(state="active")), 2)

        # 恢复在线后 comm_lost 自动闭合（2 周期）
        self.tick(values={"temperature": 25.0})
        resolved = self.tick(values={"temperature": 25.0})
        self.assertTrue(any(e["type"] == "alarm:resolved" and
                            e["alarm_id"] == "MM01-TH-01:comm_lost" for e in resolved))

    def test_rate_of_change_alarm(self) -> None:
        self.alarms.evaluate(snapshot("MM01-METER-01", 1000, {"voltage_a": 220.0},
                                      template_id="ID2"), now_ms=1000)
        drain(self.hub)
        for i in range(1, 4):
            self.alarms.evaluate(snapshot("MM01-METER-01", 1000 + i * 1000,
                                          {"voltage_a": 220.0 + 20 * i},
                                          template_id="ID2"), now_ms=1000 + i * 1000)
        events = drain(self.hub)
        new = [e for e in events if e["type"] == "alarm:new" and e["key"] == "voltage_a"]
        self.assertEqual(len(new), 1)
        self.assertEqual(new[0]["level"], "critical")

    def test_ack_silence_note_and_restart_persistence(self) -> None:
        for _ in range(3):
            self.tick(values={"temperature": 33.0})
        ack = self.alarms.ack("MM01-TH-01:temperature:high", by="ops", note="处理中")
        assert ack is not None
        self.assertEqual(ack["state"], "acked")
        self.assertEqual(ack["ack_by"], "ops")
        sil = self.alarms.silence("MM01-TH-01:temperature:high", duration_s=600)
        assert sil is not None
        self.assertEqual(sil["state"], "silenced")
        self.assertIsNotNone(sil["silenced_until"])
        noted = self.alarms.add_note("MM01-TH-01:temperature:high", "已派单")
        assert noted is not None
        self.assertEqual(noted["note"], "已派单")

        # 模拟后端重启：同库新建引擎与告警引擎
        self.engine.dispose()
        engine2 = init_db(make_engine(self.db_url))
        store2 = TelemetryStore(engine2)
        alarms2 = AlarmEngine(store2, WebSocketHub(), self.cfg)
        active = alarms2.active_alarms()
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0]["state"], "silenced")
        self.assertEqual(active[0]["note"], "已派单")
        engine2.dispose()


class AlarmHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_url = f"sqlite:///{Path(cls.tmp.name) / 'http_alarms.db'}"
        cls.port = cls._free_port()
        cls.env = dict(os.environ, IOT_DATABASE_URL=cls.db_url, IOT_MQTT_HOST="127.0.0.1",
                       IOT_MQTT_PORT="1", IOT_HTTP_PORT=str(cls.port))
        engine = init_db(make_engine(cls.db_url))
        store = TelemetryStore(engine)
        hub = WebSocketHub()
        cfg = AlarmConfig(debounce_periods=3, recover_periods=3, rules=AlarmConfig.load().rules)
        alarms = AlarmEngine(store, hub, cfg)
        for i in range(3):
            alarms.evaluate(snapshot("MM01-TH-01", 1000 + i * 1000,
                                     {"temperature": 33.0}), now_ms=1000 + i * 1000)
        asyncio.run(hub.flush())
        engine.dispose()
        cls.proc = cls._start_backend()
        cls._wait_ready()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        cls.tmp.cleanup()

    @staticmethod
    def _free_port() -> int:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    @classmethod
    def _start_backend(cls) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--app-dir", "src/backend",
             "--host", "127.0.0.1", "--port", str(cls.port)],
            cwd=ROOT, env=cls.env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )

    @classmethod
    def _wait_ready(cls) -> None:
        for _ in range(50):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/health", timeout=1) as r:
                    if r.status == 200:
                        return
            except OSError:
                time.sleep(0.1)
        raise RuntimeError("backend failed to start")

    def _req(self, path: str, method: str = "GET", body: dict | None = None) -> dict | list:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            return json.load(r)

    def test_alarm_rest_flow(self) -> None:
        alarms = self._req("/api/alarms?state=active")
        self.assertEqual(len(alarms), 1)
        alarm_id = alarms[0]["alarm_id"]
        acked = self._req(f"/api/alarms/{alarm_id}/ack", "POST", {"by": "tester", "note": "收到"})
        self.assertEqual(acked["state"], "acked")
        silenced = self._req(f"/api/alarms/{alarm_id}/silence", "POST", {"duration_s": 60})
        self.assertEqual(silenced["state"], "silenced")
        noted = self._req(f"/api/alarms/{alarm_id}/note", "POST", {"note": "处理中"})
        self.assertEqual(noted["note"], "处理中")


if __name__ == "__main__":
    unittest.main()
