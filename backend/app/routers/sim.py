import asyncio
from typing import Dict, List

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from ..sim.runner import manager

router = APIRouter(prefix="/api/sim", tags=["simulation"])


def guard(fn, *args):
    try:
        return fn(*args)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(400, str(exc))
    except TimeoutError:
        raise HTTPException(503, "The simulation did not respond in time.")


class Control(BaseModel):
    action: str            # start / pause / resume / reset / stop


class Mode(BaseModel):
    mode: str              # manual / fixed / adaptive


class Speed(BaseModel):
    speed: float = Field(ge=0.25, le=20)


class Flows(BaseModel):
    flows: Dict[str, float]


class Manual(BaseModel):
    approach: str
    moves: List[str]
    duration: float = Field(default=20, ge=0, le=600)


class Fixed(BaseModel):
    timings: Dict[str, float]


class Adaptive(BaseModel):
    max_green: float = Field(ge=10, le=180)


class EmergencySettings(BaseModel):
    enabled: bool
    detection_distance: float = Field(ge=20, le=190)
    random_per_hour: float = Field(ge=0, le=120)
    types: Dict[str, bool]


class Dispatch(BaseModel):
    type: str
    approach: str
    move: str = "straight"


@router.get("/status")
def status():
    return manager.status()


@router.get("/network")
def network():
    if not manager.geometry:
        raise HTTPException(409, manager.error or "Simulation is starting...")
    return manager.geometry


@router.post("/control")
def control(body: Control):
    if body.action == "start":
        manager.start()
    elif body.action == "stop":
        manager.stop()
    elif body.action in ("pause", "resume"):
        manager.paused = body.action == "pause"
    elif body.action == "reset":
        if not manager.running:
            manager.start()
        else:
            guard(manager.reset)
    else:
        raise HTTPException(400, "Unknown action")
    return manager.status()


@router.post("/mode")
def set_mode(body: Mode):
    guard(manager.set_mode, body.mode)
    return manager.status()


@router.post("/speed")
def set_speed(body: Speed):
    manager.speed = body.speed
    return manager.status()


@router.post("/flows")
def set_flows(body: Flows):
    def fn():
        for a, v in body.flows.items():
            if a in manager.ix.flows:
                manager.ix.flows[a] = max(0.0, min(float(v), 1500.0))
    guard(manager.do, fn)
    return manager.status()


@router.post("/manual")
def manual(body: Manual):
    if manager.mode != "manual":
        guard(manager.set_mode, "manual")
    guard(manager.manual, body.approach, body.moves, body.duration)
    return {"ok": True}


@router.post("/manual/stop")
def manual_stop():
    guard(manager.manual_stop)
    return {"ok": True}


@router.post("/fixed")
def fixed(body: Fixed):
    if sum(max(v, 0) for v in body.timings.values()) <= 0:
        raise HTTPException(400, "At least one road needs a green time above zero.")
    guard(manager.do, lambda: manager.controllers["fixed"].set_timings(body.timings))
    manager.log("fixed", f"Timings set to {body.timings}")
    return manager.status()


@router.post("/adaptive")
def adaptive(body: Adaptive):
    manager.controllers["adaptive"].max_green = body.max_green
    return manager.status()


@router.post("/adaptive/reload")
def adaptive_reload():
    guard(manager.do, manager.controllers["adaptive"].load_model)
    return manager.status()


@router.post("/emergency/settings")
def emergency_settings(body: EmergencySettings):
    manager.emergency.update(body.model_dump())
    manager.log("emergency", f"Priority settings updated (enabled={body.enabled})")
    return manager.status()


@router.post("/emergency/dispatch")
def emergency_dispatch(body: Dispatch):
    return {"vehicle_id": guard(manager.dispatch, body.type, body.approach, body.move)}


@router.get("/heatmap")
def heatmap(kind: str = "density"):
    return guard(manager.do, lambda: manager.ix.heatmap(kind))


@router.post("/heatmap/reset")
def heatmap_reset():
    def fn():
        manager.ix.density[:] = 0
        manager.ix.congestion[:] = 0
    guard(manager.do, fn)
    return {"ok": True}


ws_router = APIRouter()


@ws_router.websocket("/ws/sim")
async def sim_socket(ws: WebSocket):
    await ws.accept()
    last = -1
    try:
        while True:
            if manager.running and manager.seq != last:
                last = manager.seq
                await ws.send_json({"running": True, **manager.frame})
            elif not manager.running:
                await ws.send_json({"running": False, "error": manager.error})
                await asyncio.sleep(0.9)
            await asyncio.sleep(0.1)
    except (WebSocketDisconnect, RuntimeError):
        pass
