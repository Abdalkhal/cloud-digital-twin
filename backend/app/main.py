"""Cloud API for the motor digital twins.

REST
  GET  /api/motors                      fleet snapshot
  GET  /api/motors/{id}/history         stored telemetry (InfluxDB)
  POST /api/motors/{id}/command         send a command to the device (needs CONTROL_TOKEN if set)
  POST /api/motors/{id}/whatif          run a what-if simulation on the twin
  GET  /api/alerts                      recent alerts
  GET  /api/model                       AI model accuracy report
  GET  /api/health                      service status
  GET  /api/config                      whether commands need a control key
WebSocket
  /ws                                   live stream of twin updates and alerts
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .engine import Models, TwinEngine
from .storage import Storage
from .transport import MqttTransport

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("api")

# When set, sending commands to motors requires this key (a public link stays view-only).
CONTROL_TOKEN = os.getenv("CONTROL_TOKEN") or None

engine = TwinEngine(Models())
storage = Storage()
clients: set[WebSocket] = set()


async def broadcast(message: dict) -> None:
    data = json.dumps(message)
    for ws in list(clients):
        try:
            await ws.send_text(data)
        except Exception:  # noqa: BLE001
            clients.discard(ws)


async def on_telemetry(msg: dict) -> None:
    snapshot, new_alerts = engine.ingest(msg)
    storage.write(msg["motor_id"], snapshot["latest"])
    await broadcast({"type": "update", "motor": snapshot})
    for a in new_alerts:
        await broadcast({"type": "alert", "alert": a.to_dict()})


transport = MqttTransport(on_telemetry)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    task = asyncio.create_task(transport.run())
    yield
    task.cancel()
    storage.close()


app = FastAPI(title="Motor Digital Twin", lifespan=lifespan)


def _twin_or_404(motor_id: str):
    if motor_id not in engine.twins:
        raise HTTPException(404, f"unknown motor {motor_id}")
    return engine.twins[motor_id]


@app.get("/api/health")
async def health():
    return {"mqtt": transport.connected, "influxdb": await asyncio.to_thread(storage.ping),
            "motors": len(engine.twins), "websocket_clients": len(clients)}


@app.get("/api/config")
async def config():
    return {"controls_protected": CONTROL_TOKEN is not None}


@app.get("/api/motors")
async def motors():
    return engine.fleet()


@app.get("/api/motors/{motor_id}/history")
async def history(motor_id: str, minutes: int = 10):
    tw = _twin_or_404(motor_id)
    try:
        rows = await asyncio.to_thread(storage.history, motor_id, min(max(minutes, 1), 24 * 60))
        return {"source": "influxdb", "points": rows}
    except Exception as e:  # noqa: BLE001
        log.warning("history from influx failed (%s); using memory", e)
        return {"source": "memory", "points": list(tw.history)}


class Command(BaseModel):
    action: Literal["bearing_fault", "cooling_failure", "overload", "set_load", "maintenance"]
    value: float | None = None


@app.post("/api/motors/{motor_id}/command")
async def command(motor_id: str, cmd: Command, authorization: str | None = Header(default=None)):
    if CONTROL_TOKEN and not secrets.compare_digest(authorization or "", f"Bearer {CONTROL_TOKEN}"):
        raise HTTPException(403, "This link is view-only. Open the dashboard with the control key to send commands.")
    _twin_or_404(motor_id)
    try:
        await transport.send_command(motor_id, cmd.model_dump(exclude_none=True))
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    return {"sent": True}


class WhatIf(BaseModel):
    load: float = Field(ge=0.1, le=1.3)
    ambient: float = Field(ge=-10, le=50)
    hours: int = Field(default=2000, ge=24, le=6000)
    repair_first: bool = False


@app.post("/api/motors/{motor_id}/whatif")
async def what_if(motor_id: str, req: WhatIf):
    _twin_or_404(motor_id)
    try:
        return engine.what_if(motor_id, req.load, req.ambient, req.hours, req.repair_first)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


@app.get("/api/alerts")
async def alerts():
    return [a.to_dict() for a in engine.alerts]


@app.get("/api/model")
async def model_report():
    return engine.models.metrics


@app.websocket("/ws")
async def websocket(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    await ws.send_text(json.dumps({
        "type": "init",
        "motors": engine.fleet(),
        "history": {mid: list(tw.history)[-300:] for mid, tw in engine.twins.items()},
        "alerts": [a.to_dict() for a in engine.alerts],
    }))
    try:
        while True:
            await ws.receive_text()  # keep-alive; clients don't send anything meaningful
    except WebSocketDisconnect:
        clients.discard(ws)


# The built dashboard is served from the same origin.
_static = Path(__file__).resolve().parent.parent / "static"
if _static.exists():
    app.mount("/", StaticFiles(directory=_static, html=True), name="dashboard")
