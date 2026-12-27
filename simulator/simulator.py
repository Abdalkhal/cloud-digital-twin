"""Factory floor simulator: plays the role of the physical motors.

Each motor runs the physics model with sensor noise and hidden manufacturing
differences, and publishes telemetry over MQTT once per tick (1 tick = 1 hour
of operation). It also listens for commands so a presenter can inject faults
or perform maintenance during a demo.

Topics
  factory/motors/<id>/telemetry   motor -> cloud
  factory/motors/<id>/commands    cloud -> motor
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time

import numpy as np
import paho.mqtt.client as mqtt

from twin.physics import MotorModel, MotorParams, MotorState

logging.basicConfig(level=logging.INFO, format="%(asctime)s simulator %(message)s")
log = logging.getLogger()

BROKER = os.getenv("MQTT_HOST", "localhost")
PORT = int(os.getenv("MQTT_PORT", "1883"))
CLIENT_ID = os.getenv("MQTT_CLIENT_ID", "factory-simulator")
CERT_DIR = os.getenv("MQTT_CERT_DIR")  # ca.pem, cert.pem, key.pem for AWS IoT Core (TLS + X.509)
TICK_SECONDS = float(os.getenv("TICK_SECONDS", "1.0"))
SEED = int(os.getenv("SEED", "7"))

# Motors start at different points in their life so a demo shows every state.
FLEET = [
    {"id": "MTR-101", "name": "Cooling Water Pump", "base_load": 0.70, "wear": 0.05},
    {"id": "MTR-102", "name": "Conveyor Drive", "base_load": 0.85, "wear": 0.35},
    {"id": "MTR-103", "name": "Air Compressor", "base_load": 0.90, "wear": 0.60},
]


class SimMotor:
    def __init__(self, cfg: dict, rng: np.random.Generator):
        self.id = cfg["id"]
        self.name = cfg["name"]
        self.base_load = cfg["base_load"]
        self.model = MotorModel(MotorParams().varied(rng), MotorState(wear=cfg["wear"], temperature=50.0))
        self.lock = threading.Lock()

    def tick(self, hour: int, rng: np.random.Generator) -> dict:
        load = float(np.clip(self.base_load + 0.15 * np.sin(2 * np.pi * hour / 24) + rng.normal(0, 0.03), 0.05, 1.3))
        ambient = float(25 + 5 * np.sin(2 * np.pi * (hour - 6) / 24) + rng.normal(0, 0.5))
        with self.lock:
            readings = self.model.step(load, ambient, rng)
            s = self.model.s
            return {
                "motor_id": self.id,
                "name": self.name,
                "ts": time.time(),
                "sim_hour": hour,
                "status": "failed" if s.failed else "running",
                "hours_since_maintenance": s.hours_since_maintenance,
                "readings": {k: round(v, 3) for k, v in readings.items()},
                # Ground truth for evaluating the twin. The twin never uses it for inference.
                "truth": {"wear": round(s.wear, 4), "faults": list(s.faults)},
            }

    def command(self, cmd: dict) -> None:
        action = cmd.get("action")
        with self.lock:
            if action in ("bearing_fault", "cooling_failure"):
                self.model.inject(action)
            elif action == "overload":
                self.base_load = 1.15
            elif action == "set_load":
                self.base_load = float(np.clip(float(cmd["value"]), 0.1, 1.3))
            elif action == "maintenance":
                self.model.maintain()
            else:
                log.warning("unknown command %s for %s", cmd, self.id)
                return
        log.info("%s <- %s", self.id, cmd)


def main() -> None:
    rng = np.random.default_rng(SEED)
    motors = {cfg["id"]: SimMotor(cfg, rng) for cfg in FLEET}

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=CLIENT_ID)
    if CERT_DIR:
        client.tls_set(ca_certs=os.path.join(CERT_DIR, "ca.pem"),
                       certfile=os.path.join(CERT_DIR, "cert.pem"),
                       keyfile=os.path.join(CERT_DIR, "key.pem"))

    def on_connect(c, _userdata, _flags, reason_code, _props):
        log.info("connected to %s:%s (%s)", BROKER, PORT, reason_code)
        c.subscribe("factory/motors/+/commands", qos=1)

    def on_message(_c, _userdata, msg):
        motor_id = msg.topic.split("/")[2]
        if motor_id in motors:
            try:
                motors[motor_id].command(json.loads(msg.payload))
            except (ValueError, KeyError) as e:
                log.warning("bad command on %s: %s", msg.topic, e)

    client.on_connect = on_connect
    client.on_message = on_message
    while True:
        try:
            client.connect(BROKER, PORT, keepalive=30)
            break
        except OSError as e:
            log.info("waiting for broker (%s)", e)
            time.sleep(2)
    client.loop_start()

    hour = 0
    next_tick = time.monotonic()
    while True:
        for m in motors.values():
            msg = m.tick(hour, rng)
            client.publish(f"factory/motors/{m.id}/telemetry", json.dumps(msg), qos=0)
        hour += 1
        next_tick += TICK_SECONDS
        time.sleep(max(0.0, next_tick - time.monotonic()))


if __name__ == "__main__":
    main()
