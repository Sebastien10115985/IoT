"""阶段 4：配置 CRUD、校验、版本化导出与采集器重载链路自动化测试。"""

from __future__ import annotations

import copy
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "src" / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.config_manager import ConfigManager, ConfigValidationError  # noqa: E402
from app.db import init_db, make_engine  # noqa: E402
from app.mqtt_client import MqttBridge  # noqa: E402
from app.store import TelemetryStore  # noqa: E402


class ConfigManagerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.db_url = f"sqlite:///{Path(self.tmp.name) / 'cfg.db'}"
        self.active_path = Path(self.tmp.name) / "points.active.json"
        self.engine = init_db(make_engine(self.db_url))
        self.manager = ConfigManager(self.engine, active_path=str(self.active_path))

    def tearDown(self) -> None:
        self.engine.dispose()
        self.tmp.cleanup()

    def test_seed_export_and_version(self) -> None:
        table = self.manager.export_table()
        self.assertEqual(len(table["devices"]), 2)
        self.assertEqual(table["config_version"], 1)
        self.assertTrue(self.active_path.exists())
        exported = json.loads(self.active_path.read_text(encoding="utf-8"))
        self.assertEqual(exported["devices"], table["devices"])
        self.assertEqual(len(self.manager.versions()), 1)
        self.assertEqual(self.manager.get_version(1)["devices"], table["devices"])

    def test_crud_device_template_point(self) -> None:
        # 新增模板与测点
        self.manager.upsert_template("ID3", name="压力传感器")
        self.manager.upsert_point("ID3", {"key": "pressure", "fc": 4, "addr": 0, "count": 1,
                                          "type": "uint16", "byte_order": "AB", "scale": 0.1, "unit": "kPa"})
        # 新增设备
        self.manager.upsert_device({"device_id": "MM01-P-01", "template_id": "ID3",
                                    "host": "127.0.0.1", "port": 5020, "slave_id": 3})
        table = self.manager.export_table()
        self.assertEqual(len(table["devices"]), 3)
        dev = next(d for d in table["devices"] if d["device_id"] == "MM01-P-01")
        self.assertEqual(dev["points"][0]["key"], "pressure")
        # 删除模板被设备引用时应拒绝
        with self.assertRaises(ConfigValidationError):
            self.manager.delete_template("ID3")
        # 删除设备与测点后再删模板
        self.manager.delete_device("MM01-P-01")
        self.manager.delete_point("ID3", "pressure")
        self.manager.delete_template("ID3")
        self.assertEqual(len(self.manager.export_table()["devices"]), 2)

    def test_invalid_config_does_not_break_effective(self) -> None:
        before = self.manager.export_table()
        version_before = before["config_version"]
        bad = copy.deepcopy(before)
        bad["devices"][0]["points"][0]["fc"] = 99
        with self.assertRaises(ConfigValidationError):
            self.manager.apply_table(bad)
        self.assertEqual(self.manager.export_table()["devices"], before["devices"])
        self.assertEqual(self.manager.export_table()["config_version"], version_before)

        # count 与类型不匹配
        bad2 = copy.deepcopy(before)
        bad2["devices"][0]["points"][0]["count"] = 2
        with self.assertRaises(ConfigValidationError):
            self.manager.apply_table(bad2)
        # 重复 device_id
        bad3 = copy.deepcopy(before)
        bad3["devices"].append(copy.deepcopy(bad3["devices"][0]))
        with self.assertRaises(ConfigValidationError):
            self.manager.apply_table(bad3)
        self.assertEqual(self.manager.export_table()["config_version"], version_before)

    def test_reload_command_and_status_feedback(self) -> None:
        cmd = self.manager.reload_command()
        self.assertEqual(cmd["version"], 1)
        self.assertEqual(Path(cmd["config_path"]), self.active_path)
        bridge = MqttBridge(Settings(), lambda s: None, TelemetryStore(self.engine),
                            on_config_status=self.manager.set_reload_result)
        bridge._handle_message(None, None, SimpleNamespace(
            topic="dc/site01/mm01/config/status",
            payload=b'{"version":1,"status":"applied","reason":"ok"}',
        ))
        assert self.manager.reload_result is not None
        self.assertEqual(self.manager.reload_result["status"], "applied")


class ConfigHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_url = f"sqlite:///{Path(cls.tmp.name) / 'http_cfg.db'}"
        cls.active = Path(cls.tmp.name) / "points.active.json"
        cls.port = cls._free_port()
        cls.env = dict(os.environ, IOT_DATABASE_URL=cls.db_url,
                       IOT_ACTIVE_POINTS_PATH=str(cls.active),
                       IOT_MQTT_HOST="127.0.0.1", IOT_MQTT_PORT="1",
                       IOT_HTTP_PORT=str(cls.port))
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

    def _req(self, path: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=3) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    def test_config_http_crud_and_validation(self) -> None:
        status, table = self._req("/api/config")
        self.assertEqual(status, 200)
        self.assertEqual(len(table["devices"]), 2)

        # 非法配置校验接口
        bad = copy.deepcopy(table)
        bad["devices"][0]["points"][0]["scale"] = -1
        status, res = self._req("/api/config/validate", "POST", bad)
        self.assertEqual((status, res["valid"]), (200, False))

        # 新增设备与导出版本
        status, res = self._req("/api/config/devices", "POST", {
            "device_id": "MM01-TEST-01", "template_id": "ID1",
            "host": "127.0.0.1", "port": 5020, "slave_id": 9,
        })
        self.assertEqual(status, 200)
        self.assertEqual(res["version"], 2)
        status, exported = self._req("/api/config/export?version=2")
        self.assertEqual(len(exported["devices"]), 3)

        # 触发重载命令（无 Broker，返回 pending），结果查询可用
        status, reload = self._req("/api/config/reload", "POST", {})
        self.assertEqual((status, reload["status"], reload["version"]), (200, "pending", 2))
        status, rs = self._req("/api/config/reload/status")
        self.assertEqual(rs["effective_version"], 2)


if __name__ == "__main__":
    unittest.main()
