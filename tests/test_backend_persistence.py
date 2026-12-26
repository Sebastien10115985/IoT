"""阶段 2：消息契约、幂等/乱序、SQLite 持久化、历史查询与降采样自动化测试。

运行：
    .venv/Scripts/python.exe -m unittest discover -s tests -v
"""

from __future__ import annotations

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
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "src" / "backend"
sys.path.insert(0, str(BACKEND))

from app.config import Settings  # noqa: E402
from app.db import init_db, make_engine  # noqa: E402
from app.mqtt_client import MqttBridge  # noqa: E402
from app.schemas import TelemetryMessage  # noqa: E402
from app.store import TelemetryStore  # noqa: E402


def frame(device_id: str, seq: int, ts: int, values: dict, quality: str = "good",
          template_id: str = "ID1") -> TelemetryMessage:
    return TelemetryMessage(
        device_id=device_id, template_id=template_id, ts=ts, seq=seq,
        quality=quality, values=values,
    )


class StoreTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db_url = f"sqlite:///{Path(self.tmp.name) / 'iot.db'}"
        self.engine = init_db(make_engine(self.db_url))
        self.store = TelemetryStore(self.engine)

    def tearDown(self) -> None:
        self.engine.dispose()
        self.tmp.cleanup()

    def test_idempotency_and_out_of_order(self) -> None:
        first = self.store.accept(frame("MM01-TH-01", 1, 1000, {"temperature": 23.5}))
        self.assertIsNotNone(first)
        assert first is not None
        self.assertEqual(first.template_id, "ID1")
        self.assertEqual(first.seq, 1)
        self.assertEqual(first.values["temperature"], 23.5)

        # 重复帧（QoS 1 重传）
        self.assertIsNone(self.store.accept(frame("MM01-TH-01", 1, 1000, {"temperature": 23.5})))
        self.assertEqual(self.store.duplicate_count, 1)
        # 乱序旧帧（旧时间戳、旧 seq）
        self.assertIsNone(self.store.accept(frame("MM01-TH-01", 0, 900, {"temperature": 21.0})))
        self.assertIsNone(self.store.accept(frame("MM01-TH-01", 0, 800, {"temperature": 21.0})))
        self.assertEqual(self.store.out_of_order_count, 2)
        # 新帧应被接受，且未被旧帧污染
        later = self.store.accept(frame("MM01-TH-01", 2, 2000, {"temperature": 24.5, "humidity": 48.0}))
        assert later is not None
        self.assertEqual(later.values["temperature"], 24.5)
        self.assertEqual(later.values["humidity"], 48.0)
        self.assertEqual(len(self.store.history("MM01-TH-01", key="temperature")["points"]), 2)

    def test_restart_persistence_and_seq_restore(self) -> None:
        self.store.accept(frame("MM01-TH-01", 10, 1000, {"temperature": 23.5}, template_id="ID1"))
        self.store.accept(frame("MM01-TH-01", 11, 2000, {"temperature": 24.5}, template_id="ID1"))
        self.engine.dispose()

        # 模拟后端重启：重新建引擎与 Store
        engine2 = init_db(make_engine(self.db_url))
        store2 = TelemetryStore(engine2)
        self.assertEqual(len(store2.history("MM01-TH-01", key="temperature")["points"]), 2)
        self.assertIsNone(store2.accept(frame("MM01-TH-01", 11, 2000, {"temperature": 99.0})))
        self.assertEqual(store2.duplicate_count, 1)
        snap = store2.get("MM01-TH-01")
        assert snap is not None
        self.assertEqual(snap.template_id, "ID1")
        self.assertEqual(snap.seq, 11)
        engine2.dispose()

    def test_collector_restart_resets_seq_watermark(self) -> None:
        # 采集器重启前已持久化到 seq=909
        self.store.accept(frame("MM01-TH-01", 908, 1000, {"temperature": 23.5}))
        self.store.accept(frame("MM01-TH-01", 909, 2000, {"temperature": 24.5}))
        self.engine.dispose()

        # 后端重启恢复水位 909，同时采集器进程重启使 seq 从 1 重新计数但 ts 更新
        engine2 = init_db(make_engine(self.db_url))
        store2 = TelemetryStore(engine2)
        recovered = store2.accept(frame("MM01-TH-01", 1, 3000, {"temperature": 25.5}))
        assert recovered is not None
        self.assertEqual(recovered.seq, 1)
        self.assertEqual(recovered.values["temperature"], 25.5)
        nxt = store2.accept(frame("MM01-TH-01", 2, 4000, {"temperature": 26.5}))
        assert nxt is not None
        self.assertEqual(nxt.seq, 2)

        # 采集器重启后的新帧也能正常落库到 telemetry 历史
        self.assertEqual(
            len(store2.history("MM01-TH-01", key="temperature")["points"]), 4
        )
        # 数据库水位已同步为 2，再次重启后端也不会退回 909
        engine2.dispose()
        engine3 = init_db(make_engine(self.db_url))
        store3 = TelemetryStore(engine3)
        self.assertIsNone(store3.accept(frame("MM01-TH-01", 2, 4000, {"temperature": 99.0})))
        self.assertEqual(store3.duplicate_count, 1)
        engine3.dispose()

    def test_migrate_legacy_seq_unique_constraint(self) -> None:
        import sqlite3

        # 构造带旧 (device_id, seq, key) 唯一约束的库
        raw = sqlite3.connect(Path(self.tmp.name) / "iot.db")
        raw.execute("DROP TABLE IF EXISTS telemetry")
        raw.execute(
            "CREATE TABLE telemetry ("
            "id INTEGER NOT NULL PRIMARY KEY AUTOINCREMENT, "
            "device_id VARCHAR NOT NULL, \"key\" VARCHAR NOT NULL, "
            "ts INTEGER NOT NULL, seq INTEGER NOT NULL, "
            "value DOUBLE NOT NULL, quality VARCHAR NOT NULL, "
            "CONSTRAINT uq_telemetry_device_seq_key UNIQUE (device_id, seq, \"key\"))"
        )
        raw.execute(
            "INSERT INTO telemetry (device_id, \"key\", ts, seq, value, quality) "
            "VALUES ('MM01-TH-01', 'temperature', 1000, 909, 25.9, 'good')"
        )
        raw.commit()
        raw.close()

        engine2 = init_db(make_engine(self.db_url))
        store2 = TelemetryStore(engine2)
        # 采集器重启后 seq=1 与旧历史 seq=909 不冲突，且 ts 更新
        accepted = store2.accept(frame("MM01-TH-01", 1, 2000, {"temperature": 26.5}))
        self.assertIsNotNone(accepted)
        self.assertEqual(
            len(store2.history("MM01-TH-01", key="temperature")["points"]), 2
        )
        engine2.dispose()

    def test_history_filter_and_downsampling(self) -> None:
        for i in range(6):
            seq = i + 1
            ts = i * 1000
            self.store.accept(frame("MM01-TH-01", seq, ts, {"temperature": 20.0 + i}))
        raw = self.store.history("MM01-TH-01", key="temperature", start=1000, end=4000, limit=2)
        self.assertEqual([p["value"] for p in raw["points"]], [21.0, 22.0])

        down = self.store.history("MM01-TH-01", key="temperature", bucket_ms=2000)
        # 桶 0: ts 0,1000 -> avg 20.5 min 20 max 21 count 2
        # 桶 2000: ts 2000,3000 -> avg 23.5 min 23 max 24 count 2
        # 桶 4000: ts 4000,5000 -> avg 25.5 min 25 max 26 count 2
        self.assertEqual(len(down["points"]), 3)
        self.assertEqual(down["bucket_ms"], 2000)
        self.assertEqual(down["points"][0]["ts"], 0)
        self.assertAlmostEqual(down["points"][0]["avg"], 20.5)
        self.assertEqual(down["points"][0]["count"], 2)
        self.assertAlmostEqual(down["points"][2]["max"], 25.0)

    def test_service_lwt_marks_devices_offline(self) -> None:
        self.store.accept(frame("MM01-TH-01", 1, 1000, {"temperature": 23.5}))
        self.store.accept(frame("MM01-METER-01", 1, 1000, {"voltage_a": 220.0}))
        events: list = []
        bridge = MqttBridge(Settings(), lambda s: None, self.store, events.append)
        bridge._handle_message(None, None, SimpleNamespace(
            topic="dc/site01/mm01/service/status",
            payload=b'{"online":false,"reason":"lwt"}',
        ))
        self.assertEqual(len(events), 2)
        self.assertTrue(all(not s.online for s in events))
        self.assertFalse(self.store.get("MM01-TH-01").online)  # type: ignore[union-attr]


class HttpHistoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.db_path = Path(cls.tmp.name) / "http.db"
        cls.db_url = f"sqlite:///{cls.db_path}"
        cls.port = cls._free_port()
        cls.env = dict(os.environ, IOT_DATABASE_URL=cls.db_url, IOT_MQTT_HOST="127.0.0.1",
                       IOT_MQTT_PORT="1", IOT_HTTP_PORT=str(cls.port))
        # 写入历史数据后启动后端
        engine = init_db(make_engine(cls.db_url))
        store = TelemetryStore(engine)
        for i in range(4):
            store.accept(frame("MM01-TH-01", i + 1, i * 1000, {"temperature": 20.0 + i}))
        engine.dispose()
        cls.proc = cls._start_backend()
        cls._wait_ready()

    @classmethod
    def tearDownClass(cls) -> None:
        cls._stop_backend()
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
    def _stop_backend(cls) -> None:
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()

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

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}", timeout=3) as r:
            return json.load(r)

    def test_http_history_and_restart_persistence(self) -> None:
        health = self._get("/api/health")
        self.assertEqual(health["mqtt"], "disconnected")

        data = self._get("/api/history?device_id=MM01-TH-01&key=temperature")
        self.assertEqual(len(data["points"]), 4)
        self.assertEqual(data["points"][0]["value"], 20.0)

        down = self._get("/api/history?device_id=MM01-TH-01&key=temperature&bucket_ms=2000")
        self.assertEqual(len(down["points"]), 2)
        self.assertAlmostEqual(down["points"][0]["avg"], 20.5)
        self.assertAlmostEqual(down["points"][1]["avg"], 22.5)

        # 重启后端，历史数据仍在
        self._stop_backend()
        self.__class__.proc = self._start_backend()
        self._wait_ready()
        data2 = self._get("/api/history?device_id=MM01-TH-01&key=temperature")
        self.assertEqual(len(data2["points"]), 4)


if __name__ == "__main__":
    unittest.main()
