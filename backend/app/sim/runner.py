"""Runs the live simulation in a background thread, applies the selected control
mode, handles emergency pre-emption and publishes frames for the dashboard."""
import queue
import threading
import time
import uuid
from concurrent.futures import Future

from ..config import SNAPSHOT_EVERY, STEP_LENGTH
from ..db import EmergencyEvent, SessionLocal, SimEvent, SimSnapshot
from .controllers import AdaptiveController, FixedController, ManualController
from .core import Intersection, approach_set
from .network import APPROACHES, EMERGENCY_TYPES, MOVES


class SimManager:
    def __init__(self):
        self.ix = None
        self.controllers = {"manual": ManualController(), "fixed": FixedController(),
                            "adaptive": AdaptiveController()}
        self.mode = "fixed"
        self.speed = 1.0
        self.paused = False
        self.running = False
        self.error = ""
        self.thread = None
        self.cmds = queue.Queue()
        self.frame, self.seq = {}, 0
        self.geometry = None
        self.run_id = uuid.uuid4().hex[:12]
        self.emergency = {"enabled": True, "detection_distance": 150.0, "random_per_hour": 0.0,
                          "types": {t: True for t in EMERGENCY_TYPES}}
        self.preempt = None
        self.emergencies_handled = 0
        self._snap_t, self._snap_arr, self._snap_co2, self._snap_fuel = 0.0, 0, 0.0, 0.0

    # ------------------------------------------------------------- lifecycle
    def start(self):
        if self.running:
            return
        self.error, self.running, self.paused = "", True, False
        self.thread = threading.Thread(target=self._loop, name="sumo-sim", daemon=True)
        self.thread.start()

    def stop(self):
        self.running = False
        if self.thread and self.thread.is_alive() and threading.current_thread() is not self.thread:
            self.thread.join(timeout=5)

    def do(self, fn, wait=True):
        """Run fn inside the simulation thread (SUMO must be driven from one thread)."""
        if not self.running:
            raise RuntimeError(self.error or "Simulation is not running. Press Start first.")
        fut = Future()
        self.cmds.put((fn, fut))
        return fut.result(timeout=10) if wait else None

    def _drain(self):
        while True:
            try:
                fn, fut = self.cmds.get_nowait()
            except queue.Empty:
                return
            try:
                fut.set_result(fn())
            except Exception as exc:
                fut.set_exception(exc)

    def _loop(self):
        try:
            self.ix = Intersection()
            self.ix.start()
            self.geometry = self.ix.network_geometry()
        except Exception as exc:
            self.error, self.running = f"Could not start SUMO: {exc}", False
            return
        try:
            while self.running:
                t0 = time.perf_counter()
                self._drain()
                if not self.paused:
                    self._tick()
                self._publish()
                delay = STEP_LENGTH / self.speed - (time.perf_counter() - t0)
                if delay > 0:
                    time.sleep(delay)
        except Exception as exc:
            self.error = f"Simulation stopped: {exc}"
        finally:
            self.running = False
            self.ix.close()
            self._drain()

    # ------------------------------------------------------------------ tick
    def _pick_emergency(self):
        cfg = self.emergency
        if not cfg["enabled"]:
            return None
        for e in self.ix.emergencies:            # already sorted by priority, then distance
            if cfg["types"].get(e["type"], True) and e["distance"] <= cfg["detection_distance"]:
                return e
        return None

    def _finish_preempt(self):
        p, now = self.preempt, self.ix.time
        self.preempt = None
        with SessionLocal() as db:
            db.add(EmergencyEvent(vehicle_id=p["id"], vehicle_type=p["type"], priority=p["priority"],
                                  approach=p["approach"], movement=p["move"], mode=p["mode"],
                                  detected_at=p["detected_at"], cleared_at=now,
                                  clearance_seconds=round(now - p["detected_at"], 1)))
            db.commit()

    def _tick(self):
        ix, ctrl = self.ix, self.controllers[self.mode]
        em = self._pick_emergency()
        if em:
            if not self.preempt or self.preempt["id"] != em["id"]:
                if self.preempt:
                    self._finish_preempt()
                self.preempt = {**em, "detected_at": ix.time, "mode": self.mode}
                self.emergencies_handled += 1
            self.preempt["distance"] = em["distance"]
            ix.signal.request(approach_set(em["approach"]))     # clear conflicts, open its road
        elif self.preempt:
            self._finish_preempt()
            ctrl.resume(ix)                                     # back to normal management
            ctrl.tick(ix, STEP_LENGTH)
        else:
            ctrl.tick(ix, STEP_LENGTH)

        rate = self.emergency["random_per_hour"]
        if rate > 0 and ix.rng.random() < rate / 3600.0 * STEP_LENGTH:
            enabled = [t for t, on in self.emergency["types"].items() if on] or list(EMERGENCY_TYPES)
            ix.add_vehicle(ix.rng.choice(APPROACHES), vtype=ix.rng.choice(enabled))

        ix.sim_step()
        if ix.time - self._snap_t >= SNAPSHOT_EVERY:
            self._snapshot()

    def _snapshot(self):
        ix = self.ix
        with SessionLocal() as db:
            db.add(SimSnapshot(run_id=self.run_id, mode=self.mode, sim_time=ix.time, counts=dict(ix.counts),
                               queues=dict(ix.queues), waits={a: round(w, 1) for a, w in ix.waits.items()},
                               total_vehicles=len(ix.vehicles), total_queue=sum(ix.queues.values()),
                               avg_wait=round(ix.avg_wait, 2), throughput=ix.arrived_total - self._snap_arr,
                               co2_g=round(ix.co2_total_g - self._snap_co2, 2),
                               fuel_ml=round(ix.fuel_total_ml - self._snap_fuel, 2)))
            db.commit()
        self._snap_t, self._snap_arr = ix.time, ix.arrived_total
        self._snap_co2, self._snap_fuel = ix.co2_total_g, ix.fuel_total_ml

    def _publish(self):
        ix = self.ix
        sig = ix.signal
        green = sorted({a for a, _ in sig.current})
        self.frame = {
            "t": ix.time, "mode": self.mode, "paused": self.paused, "speed": self.speed,
            "signal": {"phase": sig.phase, "green": green, "elapsed": round(sig.green_elapsed, 1)},
            "lights": ix.lights(), "vehicles": ix.vehicles,
            "approaches": {a: {"count": ix.counts[a], "queue": ix.queues[a], "wait": round(ix.waits[a], 1)}
                           for a in APPROACHES},
            "totals": {"vehicles": len(ix.vehicles), "queue": sum(ix.queues.values()),
                       "avg_wait": round(ix.avg_wait, 1), "served": ix.arrived_total,
                       "co2_kg": round(ix.co2_total_g / 1000, 2), "fuel_l": round(ix.fuel_total_ml / 1000, 2)},
            "controller": self.controllers[self.mode].status(ix),
            "emergency": {"active": self.preempt, "handled": self.emergencies_handled,
                          "approaching": ix.emergencies},
            "flows": ix.flows,
        }
        self.seq += 1

    # -------------------------------------------------------------- commands
    @staticmethod
    def log(kind, detail):
        with SessionLocal() as db:
            db.add(SimEvent(kind=kind, detail=detail))
            db.commit()

    def status(self):
        return {"running": self.running, "paused": self.paused, "error": self.error, "mode": self.mode,
                "speed": self.speed, "run_id": self.run_id, "backend": self.ix.backend if self.ix else "",
                "sim_time": self.ix.time if self.ix else 0, "emergency": self.emergency,
                "fixed": self.controllers["fixed"].timings,
                "adaptive": {"policy": "PPO" if self.controllers["adaptive"].model is not None else "heuristic",
                             "message": self.controllers["adaptive"].model_error,
                             "max_green": self.controllers["adaptive"].max_green},
                "flows": self.ix.flows if self.ix else {},
                "emergency_types": EMERGENCY_TYPES}

    def set_mode(self, mode):
        if mode not in self.controllers:
            raise ValueError("Unknown mode")

        def fn():
            self.mode = mode
            self.controllers[mode].resume(self.ix)
        self.do(fn)
        self.log("mode", f"Switched to {mode} control")

    def reset(self):
        def fn():
            if self.preempt:
                self._finish_preempt()
            flows = dict(self.ix.flows)
            self.ix.start()
            self.ix.flows = flows
            self.run_id = uuid.uuid4().hex[:12]
            self._snap_t, self._snap_arr, self._snap_co2, self._snap_fuel = 0.0, 0, 0.0, 0.0
            for c in self.controllers.values():
                c.resume(self.ix)
        self.do(fn)
        self.log("reset", "Simulation reset")

    def manual(self, approach, moves, duration):
        if approach not in APPROACHES or not moves or any(m not in MOVES for m in moves):
            raise ValueError("Pick a road and at least one movement")
        self.do(lambda: self.controllers["manual"].command(approach, moves, duration))
        self.log("manual", f"Opened {approach} {'/'.join(moves)} for {duration:.0f}s")

    def manual_stop(self):
        self.do(self.controllers["manual"].stop)
        self.log("manual", "All signals set to red")

    def dispatch(self, vtype, approach, move):
        if vtype not in EMERGENCY_TYPES or approach not in APPROACHES or move not in MOVES:
            raise ValueError("Invalid emergency vehicle request")
        vid = self.do(lambda: self.ix.add_vehicle(approach, move, vtype))
        self.log("emergency", f"Dispatched {vtype} from {approach} going {move}")
        return vid


manager = SimManager()
