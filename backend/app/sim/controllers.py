"""The three traffic-control modes. Each controller only *requests* which
movements should be green; SignalHead handles the safe yellow / all-red change."""
from ..config import PPO_MODEL_PATH
from .core import MAX_GREEN, approach_set
from .network import APPROACHES, MOVES

NAMES = {"N": "North", "E": "East", "S": "South", "W": "West"}
DECISION_INTERVAL = 5.0     # seconds between adaptive decisions (also the minimum green)


# ------------------------------------------------------------------ mode 1
class ManualController:
    name = "manual"

    def __init__(self):
        self.approach, self.moves, self.duration, self.remaining = None, [], 0.0, 0.0

    def command(self, approach, moves, duration):
        self.approach, self.moves = approach, [m for m in moves if m in MOVES]
        self.duration = self.remaining = float(duration)

    def stop(self):
        self.approach, self.moves, self.remaining = None, [], 0.0

    def resume(self, ix):
        self.stop()

    def tick(self, ix, dt):
        if self.approach is None:
            ix.signal.request(())
            return
        target = frozenset((self.approach, m) for m in self.moves)
        ix.signal.request(target)
        if ix.signal.settled and self.duration > 0:     # duration 0 = hold until changed
            self.remaining -= dt
            if self.remaining <= 0:
                self.stop()

    def status(self, ix):
        return {"approach": self.approach, "moves": self.moves, "duration": self.duration,
                "remaining": round(max(self.remaining, 0), 1)}


# ------------------------------------------------------------------ mode 2
class FixedController:
    name = "fixed"

    def __init__(self):
        self.timings = {"N": 30.0, "E": 30.0, "S": 30.0, "W": 30.0}
        self.idx, self.elapsed = 0, 0.0

    def set_timings(self, timings):
        for a in APPROACHES:
            if a in timings:
                self.timings[a] = max(0.0, min(float(timings[a]), 300.0))

    def resume(self, ix):
        self.elapsed = 0.0

    def _advance(self):
        for _ in range(4):
            self.idx = (self.idx + 1) % 4
            if self.timings[APPROACHES[self.idx]] > 0:
                break
        self.elapsed = 0.0

    def tick(self, ix, dt):
        a = APPROACHES[self.idx]
        if self.timings[a] <= 0:
            self._advance()
            a = APPROACHES[self.idx]
        ix.signal.request(approach_set(a))
        if ix.signal.settled:
            self.elapsed += dt
            if self.elapsed >= self.timings[a]:
                self._advance()

    def status(self, ix):
        a = APPROACHES[self.idx]
        return {"timings": self.timings, "approach": a,
                "remaining": round(max(self.timings[a] - self.elapsed, 0), 1),
                "cycle": sum(self.timings.values()) + 4 * 4.0}


# ------------------------------------------------------------------ mode 3
def heuristic_policy(ix, current):
    """Fallback when no trained PPO model is available: serve the road with the
    highest pressure (queue + waiting time), keep green while cars still arrive."""
    def score(a):
        return ix.queues[a] + ix.waits[a] / 10.0 + (2.0 if a == current and ix.near[a] else 0.0)
    return max(APPROACHES, key=score)


def shield(ix, action, current, green_elapsed, max_green=MAX_GREEN):
    """Safety / logic layer applied on top of the policy's choice (same rules in
    training and live):  never give green to an empty road, never starve others."""
    busiest = max(APPROACHES, key=lambda a: (ix.queues[a], ix.counts[a]))
    if sum(ix.counts.values()) == 0:
        return current or action
    if ix.counts[action] == 0:                                   # skip empty road
        action = busiest
    if action == current and green_elapsed >= max_green:         # max green reached
        others = [a for a in APPROACHES if a != current and ix.counts[a] > 0]
        if others:
            action = max(others, key=lambda a: (ix.waits[a], ix.queues[a]))
    return action


class AdaptiveController:
    name = "adaptive"

    def __init__(self):
        self.model, self.model_error = None, ""
        self.current = None
        self.since_decision = DECISION_INTERVAL
        self.max_green = MAX_GREEN
        self.last_reason = "starting"
        self.decisions = 0
        self.load_model()

    def load_model(self):
        self.model = None
        if not PPO_MODEL_PATH.exists():
            self.model_error = "No trained model found - using the built-in adaptive heuristic. Run train_ppo.py."
            return
        try:
            from stable_baselines3 import PPO
            self.model = PPO.load(str(PPO_MODEL_PATH), device="cpu")
            self.model_error = ""
        except Exception as exc:  # missing package or incompatible file
            self.model_error = f"Could not load PPO model ({exc}); using the adaptive heuristic."

    def resume(self, ix):
        self.current = None
        self.since_decision = DECISION_INTERVAL

    def tick(self, ix, dt):
        if not ix.signal.settled:
            return
        self.since_decision += dt
        if self.current is not None and self.since_decision < DECISION_INTERVAL:
            return
        elapsed = ix.signal.green_elapsed if ix.signal.current == approach_set(self.current or "") else 0.0
        if self.model is not None:
            action, _ = self.model.predict(ix.observation(self.current, elapsed), deterministic=True)
            choice = APPROACHES[int(action)]
        else:
            choice = heuristic_policy(ix, self.current)
        final = shield(ix, choice, self.current, elapsed, self.max_green)
        name = NAMES[final]
        if final != choice:
            self.last_reason = (f"{NAMES[choice]} is empty, skipped to {name}" if ix.counts[choice] == 0
                                else f"maximum green reached, switching to {name}")
        elif final == self.current:
            self.last_reason = f"extending green for {name}, {ix.counts[final]} vehicles still approaching"
        else:
            self.last_reason = (f"switching to {name}, queue {ix.queues[final]}, "
                                f"longest wait {ix.waits[final]:.0f}s")
        self.current = final
        self.decisions += 1
        self.since_decision = 0.0
        ix.signal.request(approach_set(final))

    def status(self, ix):
        return {"approach": self.current, "policy": "PPO" if self.model is not None else "heuristic",
                "model_message": self.model_error, "reason": self.last_reason,
                "max_green": self.max_green, "decisions": self.decisions,
                "green_elapsed": round(ix.signal.green_elapsed, 1)}
