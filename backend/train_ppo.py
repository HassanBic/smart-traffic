"""Train (or re-train) the PPO traffic-signal agent.

    python train_ppo.py                  # default 150k decisions
    python train_ppo.py --steps 300000
    python train_ppo.py --evaluate       # compare saved model vs fixed-time vs heuristic

The model is saved to models/ppo_traffic.zip and picked up automatically the
next time the backend starts (or when you press "Reload model" in the dashboard).
"""
import argparse

import numpy as np

from app.config import PPO_MODEL_PATH, STEP_LENGTH
from app.sim.controllers import AdaptiveController, FixedController
from app.sim.core import Intersection
from app.sim.env import TrafficEnv

SCENARIOS = {
    "balanced": {"N": 400, "E": 400, "S": 400, "W": 400},
    "north-south rush": {"N": 800, "E": 200, "S": 700, "W": 150},
    "one busy road": {"N": 900, "E": 100, "S": 100, "W": 100},
    "light traffic": {"N": 150, "E": 120, "S": 150, "W": 100},
}


def run_controller(controller, flows, seconds=1800, seed=7):
    ix = Intersection(seed=seed)
    ix.start()
    ix.flows = dict(flows)
    waits, queues = [], []
    for _ in range(int(seconds / STEP_LENGTH)):
        controller.tick(ix, STEP_LENGTH)
        ix.sim_step()
        waits.append(ix.avg_wait)
        queues.append(sum(ix.queues.values()))
    result = {"avg_wait": float(np.mean(waits)), "avg_queue": float(np.mean(queues)),
              "served": ix.arrived_total, "co2_kg": ix.co2_total_g / 1000}
    ix.close()
    return result


def evaluate():
    print(f"{'scenario':<20}{'controller':<14}{'avg wait s':>11}{'avg queue':>11}{'served':>8}{'CO2 kg':>8}")
    for name, flows in SCENARIOS.items():
        heuristic = AdaptiveController()
        heuristic.model = None
        ppo = AdaptiveController()
        rows = [("fixed 30s", FixedController()), ("heuristic", heuristic)]
        if ppo.model is not None:
            rows.append(("PPO", ppo))
        for label, ctrl in rows:
            r = run_controller(ctrl, flows)
            print(f"{name:<20}{label:<14}{r['avg_wait']:>11.1f}{r['avg_queue']:>11.1f}{r['served']:>8}{r['co2_kg']:>8.1f}")


def train(steps):
    from stable_baselines3 import PPO
    from stable_baselines3.common.monitor import Monitor
    env = Monitor(TrafficEnv(episode_seconds=1800, seed=1))
    model = PPO("MlpPolicy", env, verbose=1, n_steps=1024, batch_size=128, gamma=0.98,
                learning_rate=3e-4, ent_coef=0.01, policy_kwargs={"net_arch": [64, 64]},
                seed=1, device="cpu")
    model.learn(total_timesteps=steps)
    model.save(str(PPO_MODEL_PATH))
    env.close()
    print(f"Saved model to {PPO_MODEL_PATH}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--steps", type=int, default=150_000)
    p.add_argument("--evaluate", action="store_true")
    a = p.parse_args()
    if not a.evaluate:
        train(a.steps)
    evaluate()
