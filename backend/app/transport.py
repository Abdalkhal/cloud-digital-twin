"""Device <-> cloud messaging over MQTT.

Locally this talks to Mosquitto in plain MQTT. In AWS it talks to AWS IoT Core over TLS,
authenticated with an X.509 client certificate: set MQTT_CERT_DIR to a folder holding
ca.pem, cert.pem and key.pem.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
from typing import Awaitable, Callable

import aiomqtt

log = logging.getLogger("transport")

TELEMETRY_TOPIC = "factory/motors/+/telemetry"


class MqttTransport:
    def __init__(self, on_telemetry: Callable[[dict], Awaitable[None]]):
        self.host = os.getenv("MQTT_HOST", "localhost")
        self.port = int(os.getenv("MQTT_PORT", "1883"))
        self.client_id = os.getenv("MQTT_CLIENT_ID", "twin-backend")
        cert_dir = os.getenv("MQTT_CERT_DIR")
        self.tls = aiomqtt.TLSParameters(
            ca_certs=os.path.join(cert_dir, "ca.pem"),
            certfile=os.path.join(cert_dir, "cert.pem"),
            keyfile=os.path.join(cert_dir, "key.pem"),
        ) if cert_dir else None
        self.on_telemetry = on_telemetry
        self.client: aiomqtt.Client | None = None

    @property
    def connected(self) -> bool:
        return self.client is not None

    async def run(self) -> None:
        while True:
            try:
                async with aiomqtt.Client(self.host, self.port, identifier=self.client_id,
                                          tls_params=self.tls) as client:
                    self.client = client
                    await client.subscribe(TELEMETRY_TOPIC)
                    log.info("subscribed to %s on %s:%s (tls=%s)", TELEMETRY_TOPIC, self.host, self.port, bool(self.tls))
                    async for message in client.messages:
                        try:
                            await self.on_telemetry(json.loads(message.payload))
                        except Exception:  # noqa: BLE001 - one bad message must not stop ingestion
                            log.exception("failed to process message on %s", message.topic)
            except aiomqtt.MqttError as e:
                self.client = None
                log.warning("MQTT connection lost (%s); retrying in 3s", e)
                await asyncio.sleep(3)

    async def send_command(self, motor_id: str, command: dict) -> None:
        if self.client is None:
            raise RuntimeError("not connected to the MQTT broker")
        await self.client.publish(f"factory/motors/{motor_id}/commands", json.dumps(command), qos=1)
