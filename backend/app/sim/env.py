"""Gymnasium environment used to train the PPO agent on the same intersection
(and the same safety shield) the dashboard runs."""
import random

import gymnasium as gym
import numpy as np
from gymnasium import spaces

from ..config import STEP_LENGTH
from .controllers import DECISION_INTERVAL, shield
from .core import OBS_SIZE, Intersection, approach_set
from .network import APPROACHES


class TrafficEnv(gym.Env):
    """Action: which road gets green for the next 5 seconds (same road = extend).
    Reward: fewer queued vehicles and shorter longest-wait is better."""
    metadata = {"render_modes": []}

    def __init__(self, episode_seconds=1800, seed=None, flows=None):
        super().__init__()
        self.observation_space = spaces.Box(0.0, 1.0, (OBS_SIZE,), np.float32)
        self.action_space = spaces.Discrete(4)
        self.episode_seconds = episode_seconds
        self.fixed_flows = flows
        self.rng = random.Random(seed)
        self.ix = Intersection(seed=seed)
        self.current = None

    def _random_flows(self):
        # Wide variety so the policy generalises: balanced, lopsided, near-empty roads.
        level = self.rng.choice([150, 300, 450, 600])
        flows = {a: max(0, int(self.rng.gauss(level, level * 0.5))) for a in APPROACHES}
        if self.rng.random() < 0.3:
            flows[self.rng.choice(APPROACHES)] = 0
        if self.rng.random() < 0.4:
            flows[self.rng.choice(APPROACHES)] = int(level * 2)
        return {a: min(v, 1100) for a, v in flows.items()}

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        self.ix.seed = self.rng.randint(1, 10**6)
        self.ix.start()
        self.ix.flows = dict(self.fixed_flows or self._random_flows())
        self.current = None
        for _ in range(int(20 / STEP_LENGTH)):       # let a few vehicles arrive
            self.ix.sim_step()
        return self.ix.observation(None, 0.0), {}

    def step(self, action):
        ix = self.ix
        elapsed = ix.signal.green_elapsed if self.current else 0.0
        target = shield(ix, APPROACHES[int(action)], self.current, elapsed)
        self.current = target
        ix.signal.request(approach_set(target))
        green_time, queue_sum, steps = 0.0, 0.0, 0
        while green_time < DECISION_INTERVAL and steps < 200:
            ix.sim_step()
            steps += 1
            queue_sum += sum(ix.queues.values())
            if ix.signal.settled:
                green_time += STEP_LENGTH
        reward = -(queue_sum / steps) / 20.0 - 0.5 * max(ix.waits.values()) / 120.0
        truncated = ix.time >= self.episode_seconds
        info = {"avg_wait": ix.avg_wait, "queue": sum(ix.queues.values()), "arrived": ix.arrived_total}
        return ix.observation(self.current, ix.signal.green_elapsed), float(reward), False, truncated, info

    def close(self):
        self.ix.close()
