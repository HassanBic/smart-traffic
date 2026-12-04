"""The intersection itself: starts SUMO, spawns traffic, drives the signal
heads safely (green -> yellow -> all-red -> green) and measures everything.
Used by both the live dashboard simulation and the PPO training environment."""
import random

import numpy as np
import traci.constants as tc

from ..config import ALL_RED_TIME, ROAD_LENGTH, STEP_LENGTH, YELLOW_TIME
from .network import (APPROACHES, DEST, EMERGENCY_TYPES, MOVES, NORMAL_TYPES,
                      build_network, sumo_binary)

TL = "C"
GRID = 100                      # heatmap cells per side
CELL = 2 * ROAD_LENGTH / GRID   # metres per cell
NEAR_DISTANCE = 50.0
OBS_SIZE = 4 * 4 + 4 + 1
MAX_GREEN = 60.0

_SUB_VARS = [tc.VAR_POSITION, tc.VAR_ANGLE, tc.VAR_SPEED, tc.VAR_TYPE, tc.VAR_ROAD_ID,
             tc.VAR_WAITING_TIME, tc.VAR_LANEPOSITION, tc.VAR_CO2EMISSION, tc.VAR_FUELCONSUMPTION]


def approach_set(a):
    """All three movements of one road."""
    return frozenset((a, m) for m in MOVES)


class SignalHead:
    """Turns a requested set of green movements into safe light changes."""

    def __init__(self):
        self.current = frozenset()   # movements showing green now
        self.target = frozenset()    # movements we want green
        self.yellow = frozenset()
        self.phase = "green"         # green / yellow / allred
        self.timer = 0.0
        self.green_elapsed = 0.0

    def request(self, target):
        self.target = frozenset(target)

    @property
    def settled(self):
        return self.phase == "green" and self.current == self.target

    def update(self, dt):
        if self.phase == "green":
            if self.target != self.current:
                closing = self.current - self.target
                if closing:
                    self.yellow, self.current = closing, self.current & self.target
                    self.phase, self.timer = "yellow", YELLOW_TIME
                else:
                    self.current, self.green_elapsed = self.target, 0.0
            else:
                self.green_elapsed += dt
        elif self.phase == "yellow":
            self.timer -= dt
            if self.timer <= 0:
                self.yellow = frozenset()
                self.phase, self.timer = "allred", ALL_RED_TIME
        elif self.phase == "allred":
            self.timer -= dt
            if self.timer <= 0:
                self.phase, self.current, self.green_elapsed = "green", self.target, 0.0

    def light(self, key):
        return "G" if key in self.current else "y" if key in self.yellow else "r"


class Intersection:
    def __init__(self, seed=None, prefer_libsumo=True):
        self.rng = random.Random(seed)
        self.seed = seed if seed is not None else random.randint(1, 10**6)
        self.prefer_libsumo = prefer_libsumo
        self.c = None
        self.backend = ""
        self.flows = {"N": 450, "E": 350, "S": 450, "W": 250}        # vehicles / hour
        self.turns = {"straight": 0.6, "left": 0.2, "right": 0.2}
        self.signal = SignalHead()
        self._reset_state()

    # ------------------------------------------------------------ lifecycle
    def _reset_state(self):
        self.time = 0.0
        self.signal = SignalHead()
        self._last_state = ""
        self._veh_n = 0
        self.meta = {}                 # vehicle id -> (approach, movement, type)
        self.vehicles = []             # [id, x, y, angle, type, speed]
        self.counts = dict.fromkeys(APPROACHES, 0)
        self.queues = dict.fromkeys(APPROACHES, 0)
        self.waits = dict.fromkeys(APPROACHES, 0.0)
        self.near = dict.fromkeys(APPROACHES, 0)
        self.emergencies = []          # emergency vehicles approaching the junction
        self.avg_wait = 0.0
        self.arrived_total = 0
        self.co2_total_g = 0.0
        self.fuel_total_ml = 0.0
        self.density = np.zeros((GRID, GRID), dtype=np.float32)
        self.congestion = np.zeros((GRID, GRID), dtype=np.float32)

    def _args(self):
        files = build_network()
        return ["-n", files["net"], "-r", files["routes"], "--step-length", str(STEP_LENGTH),
                "--no-step-log", "true", "--no-warnings", "true", "--time-to-teleport", "-1",
                "--seed", str(self.seed)]

    def start(self):
        args = self._args()
        if self.c is not None:
            self.c.load(args)
        else:
            c = None
            if self.prefer_libsumo:
                try:
                    import libsumo as c
                    self.backend = "libsumo"
                except ImportError:
                    c = None
            if c is None:
                import traci as c
                self.backend = "traci"
            c.start([sumo_binary("sumo")] + args)
            self.c = c
        self._reset_state()
        links = self.c.trafficlight.getControlledLinks(TL)
        self.link_map = []
        for link in links:
            in_lane, out_lane = link[0][0], link[0][1]
            a, out = in_lane.split("_")[0], out_lane.split("_")[0]
            self.link_map.append((a, next(m for m in MOVES if DEST[a][m] == out)))
        self.edge_len = self.c.lane.getLength("N_in_0")
        self._apply_lights()

    def close(self):
        if self.c is not None:
            try:
                self.c.close()
            except Exception:
                pass
            self.c = None

    def network_geometry(self):
        """Lane shapes for the dashboard canvas."""
        c, lanes = self.c, []
        lane_move = {}
        for (a, m), link in zip(self.link_map, c.trafficlight.getControlledLinks(TL)):
            lane_move[link[0][0]] = (a, m)
        for lid in c.lane.getIDList():
            a, m = lane_move.get(lid, (None, None))
            lanes.append({"id": lid, "shape": [[round(x, 2), round(y, 2)] for x, y in c.lane.getShape(lid)],
                          "width": c.lane.getWidth(lid), "internal": lid.startswith(":"),
                          "approach": a, "move": m})
        return {"lanes": lanes, "size": ROAD_LENGTH}

    # --------------------------------------------------------------- traffic
    def add_vehicle(self, approach, move=None, vtype=None):
        if move is None:
            move = self.rng.choices(MOVES, [self.turns[m] for m in MOVES])[0]
        if vtype is None:
            vtype = self.rng.choices(list(NORMAL_TYPES), list(NORMAL_TYPES.values()))[0]
        self._veh_n += 1
        vid = f"{vtype}_{self._veh_n}"
        self.c.vehicle.add(vid, f"{approach}_{move}", typeID=vtype, departLane="best", departSpeed="max")
        self.meta[vid] = (approach, move, vtype)
        return vid

    def _spawn(self):
        backlog = self.c.simulation.getMinExpectedNumber() - len(self.vehicles)
        if backlog > 20:
            return
        for a in APPROACHES:
            if self.rng.random() < self.flows[a] / 3600.0 * STEP_LENGTH:
                self.add_vehicle(a)

    # ---------------------------------------------------------------- lights
    def _apply_lights(self):
        state = "".join(self.signal.light(k) for k in self.link_map)
        if state != self._last_state:
            self.c.trafficlight.setRedYellowGreenState(TL, state)
            self._last_state = state

    def lights(self):
        return {a: {m: self.signal.light((a, m)) for m in MOVES} for a in APPROACHES}

    # ------------------------------------------------------------------ step
    def sim_step(self):
        c = self.c
        self._spawn()
        self.signal.update(STEP_LENGTH)
        self._apply_lights()
        c.simulationStep()
        self.time = c.simulation.getTime()
        for vid in c.simulation.getDepartedIDList():
            c.vehicle.subscribe(vid, _SUB_VARS)
        arrived = c.simulation.getArrivedIDList()
        self.arrived_total += len(arrived)
        for vid in arrived:
            self.meta.pop(vid, None)
        self._measure(c.vehicle.getAllSubscriptionResults())

    def _measure(self, results):
        counts = dict.fromkeys(APPROACHES, 0)
        queues = dict.fromkeys(APPROACHES, 0)
        waits = dict.fromkeys(APPROACHES, 0.0)
        near = dict.fromkeys(APPROACHES, 0)
        vehicles, emergencies = [], []
        wait_sum, wait_n, co2, fuel = 0.0, 0, 0.0, 0.0
        for vid, r in results.items():
            x, y = r[tc.VAR_POSITION]
            speed, vtype, road = r[tc.VAR_SPEED], r[tc.VAR_TYPE], r[tc.VAR_ROAD_ID]
            vehicles.append([vid, round(x, 1), round(y, 1), round(r[tc.VAR_ANGLE]), vtype, round(speed, 1)])
            co2 += r[tc.VAR_CO2EMISSION]
            fuel += r[tc.VAR_FUELCONSUMPTION]
            i, j = int((x + ROAD_LENGTH) / CELL), int((y + ROAD_LENGTH) / CELL)
            if 0 <= i < GRID and 0 <= j < GRID:
                self.density[j, i] += STEP_LENGTH
                if speed < 0.5:
                    self.congestion[j, i] += STEP_LENGTH
            if road.endswith("_in"):
                a = road[0]
                wait = r[tc.VAR_WAITING_TIME]
                dist = self.edge_len - r[tc.VAR_LANEPOSITION]
                counts[a] += 1
                wait_sum += wait
                wait_n += 1
                if speed < 0.1:
                    queues[a] += 1
                if wait > waits[a]:
                    waits[a] = wait
                if dist < NEAR_DISTANCE:
                    near[a] += 1
                if vtype in EMERGENCY_TYPES:
                    _, move, _ = self.meta.get(vid, (a, "straight", vtype))
                    emergencies.append({"id": vid, "type": vtype, "approach": a, "move": move,
                                        "priority": EMERGENCY_TYPES[vtype]["priority"],
                                        "distance": round(dist, 1)})
        self.vehicles, self.counts, self.queues, self.waits, self.near = vehicles, counts, queues, waits, near
        self.emergencies = sorted(emergencies, key=lambda e: (e["priority"], e["distance"]))
        self.avg_wait = wait_sum / wait_n if wait_n else 0.0
        self.co2_total_g += co2 * STEP_LENGTH / 1000.0           # mg/s -> g
        self.fuel_total_ml += fuel * STEP_LENGTH / 750.0         # mg/s -> ml (petrol ~0.75 g/ml)

    # ------------------------------------------------------------- RL helpers
    def observation(self, current, green_elapsed):
        obs = []
        for a in APPROACHES:
            obs += [min(self.counts[a] / 40.0, 1.0), min(self.queues[a] / 40.0, 1.0),
                    min(self.waits[a] / 120.0, 1.0), min(self.near[a] / 15.0, 1.0)]
        obs += [1.0 if a == current else 0.0 for a in APPROACHES]
        obs.append(min(green_elapsed / MAX_GREEN, 1.0))
        return np.array(obs, dtype=np.float32)

    def heatmap(self, kind):
        grid = self.congestion if kind == "congestion" else self.density
        peak = float(grid.max()) or 1.0
        js, is_ = np.nonzero(grid)
        cells = [[int(i), int(j), round(float(grid[j, i]) / peak, 3)] for j, i in zip(js, is_)]
        return {"grid": GRID, "cell": CELL, "size": ROAD_LENGTH, "peak_vehicle_seconds": round(peak, 1), "cells": cells}
