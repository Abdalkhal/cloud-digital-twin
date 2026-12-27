"""Time-series storage in InfluxDB. The app keeps working (memory only) if InfluxDB is down."""
from __future__ import annotations

import logging
import os

from influxdb_client import InfluxDBClient, Point, WriteOptions

log = logging.getLogger("storage")

READING_FIELDS = ("temperature", "vibration", "current", "rpm", "power_kw", "load", "ambient")
TWIN_FIELDS = ("health_pct", "wear_est", "rul_hours", "anomaly_score")


class Storage:
    def __init__(self):
        self.url = os.getenv("INFLUX_URL", "http://localhost:8086")
        self.org = os.getenv("INFLUX_ORG", "digital-twin")
        self.bucket = os.getenv("INFLUX_BUCKET", "telemetry")
        self.client = InfluxDBClient(url=self.url, token=os.getenv("INFLUX_TOKEN", ""), org=self.org, timeout=5000)
        self.writer = self.client.write_api(write_options=WriteOptions(batch_size=100, flush_interval=2000))
        self.enabled = True

    def write(self, motor_id: str, point: dict) -> None:
        if not self.enabled:
            return
        p = Point("telemetry").tag("motor_id", motor_id).time(int(point["ts"] * 1e9))
        for k in READING_FIELDS:
            p.field(k, float(point["readings"][k]))
        for k in TWIN_FIELDS:
            v = point["twin"].get(k)
            if v is not None:
                p.field(k, float(v))
        p.field("status", point["twin"]["status"])
        p.field("sim_hour", int(point["sim_hour"]))
        try:
            self.writer.write(bucket=self.bucket, record=p)
        except Exception as e:  # noqa: BLE001 - storage must never break ingestion
            log.warning("influx write failed: %s", e)

    def history(self, motor_id: str, minutes: int, max_points: int = 400) -> list[dict]:
        every = max(1, minutes * 60 // max_points)
        query = f'''
from(bucket: "{self.bucket}")
  |> range(start: -{minutes}m)
  |> filter(fn: (r) => r._measurement == "telemetry" and r.motor_id == "{motor_id}")
  |> filter(fn: (r) => r._field != "status")
  |> aggregateWindow(every: {every}s, fn: mean, createEmpty: false)
  |> pivot(rowKey: ["_time"], columnKey: ["_field"], valueColumn: "_value")
'''
        tables = self.client.query_api().query(query, org=self.org)
        rows = []
        for table in tables:
            for rec in table.records:
                v = rec.values
                rows.append({
                    "ts": rec.get_time().timestamp(),
                    "sim_hour": v.get("sim_hour"),
                    "readings": {k: v.get(k) for k in READING_FIELDS},
                    "twin": {k: v.get(k) for k in TWIN_FIELDS},
                })
        rows.sort(key=lambda r: r["ts"])
        return rows

    def ping(self) -> bool:
        try:
            return self.client.ping()
        except Exception:  # noqa: BLE001
            return False

    def close(self) -> None:
        self.writer.close()
        self.client.close()
