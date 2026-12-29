"""L1: Isolation Forest over room readings. Learns ordinary days, flags combinations it has not seen."""
import numpy as np
from sklearn.ensemble import IsolationForest

from .layout import UNITS


def features(room) -> list[float]:
    r = room.last
    return [r["co2"], room.change("co2", 900), r["t"], room.change("t", 900), r["rh"], room.change("rh", 900)]


class Anomaly:
    def __init__(self) -> None:
        self.model, self.limit = None, 0.0

    def fit(self, x: np.ndarray) -> "Anomaly":
        self.model = IsolationForest(n_estimators=60, random_state=0).fit(x)
        s = self.model.score_samples(x)
        self.limit = float(s.min() - 0.02)       # stranger than anything in training
        return self

    def odd(self, room) -> bool:
        if self.model is None or len(room.hist) < 90 or not all(k in room.last for k in ("co2", "t", "rh")):
            return False
        return bool(self.model.score_samples([features(room)])[0] < self.limit)


def train(hours: float = 10, seeds: int = 2) -> Anomaly:
    """Trained on ordinary simulated days. Retrain on real logs with `python -m nivas.anomaly`."""
    from .clock import ManualClock
    from .hub import Hub
    from .sim.nodes import Simulator

    x = []
    for seed in range(seeds):
        rng, ck, box = np.random.default_rng(seed), ManualClock(), {}
        hub = Hub(ck, lambda t, p: None)
        box["s"] = sim = Simulator(hub.ingest, seed=seed + 20, outdoor={"t": float(rng.uniform(26, 33))})
        for k in range(int(hours * 120)):
            if k % 60 == 0:
                u = UNITS[int(rng.integers(6))]
                sim.b.set(f"{u}/living", people=int(rng.integers(0, 5)), window=int(rng.random() < 0.4))
                sim.b.set(f"{u}/bedroom", people=int(rng.integers(0, 3)), window=int(rng.random() < 0.3))
                sim.b.set(f"{u}/kitchen", cook=int(rng.random() < 0.3))
            ck.advance(30)
            sim.advance(30)
            sim.poll(ck.sim(), True)
            if k > 40 and k % 6 == 0:
                x += [features(hub.rooms[f"{u}/{n}"]) for u in UNITS for n in ("living", "bedroom")]
    return Anomaly().fit(np.array(x))
