"""Self-check: is every node alive and is every sensor telling the truth?

Rules catch clear faults (no signal, stuck, garbage, impossible values). A small
on-device model learns what each healthy signal looks like and catches subtle
ones, such as a loose wire. A fault never cancels or hides a gas alarm.
"""
import math
from collections import deque

import numpy as np

EXPECTED = {
    "living": ("t", "rh", "co2", "pir", "db"),
    "bedroom": ("t", "rh", "co2", "pir", "db"),
    "kitchen": ("t", "rh", "lpg"),
    "bathroom": ("t", "rh", "co"),
    "corridor": ("co", "lpg", "pir"),
}
DEVICE = {"t": "climate", "rh": "climate", "co2": "air", "lpg": "gas", "co": "co", "pir": "presence", "db": "sound"}
SAFETY = {"gas", "co"}                    # devices people's lives depend on
RANGE = {"t": (-10, 60), "rh": (1, 100), "co2": (350, 10000), "co": (0, 10000), "lpg": (0, 50000), "db": (15, 140)}
JUMP = {"t": 3.0, "rh": 15.0, "co2": 300.0, "co": 40.0, "lpg": 500.0}   # no room swings back and forth this fast
STUCK = ("co2", "lpg", "db")              # these always move a little; a DHT11 or CO in clean air may not
STUCK_S, STUCK_N = 120.0, 20
FIXED_S = 20.0
SILENT_N = {"t": 8, "rh": 8}              # a DHT11 drops the odd reading, so wait longer than the usual 3
HOLD_S = 10.0                             # carry the last good value over a dropped reading
DROPS = 7                                 # separate gaps in the last 40 readings that suggest a loose wire
WINDOW = 40                               # samples the model looks at
RANK = ("missing", "erratic", "frozen", "wrong", "suspect")
LEARNED = ("t", "rh", "co2", "co", "lpg")


def number(v) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return None
    return float(v)


class RoomHealth:
    def __init__(self, room: str) -> None:
        self.expected = EXPECTED[room]
        self.buf = {k: deque(maxlen=60) for k in self.expected}
        self.same: dict = {}
        self.faults: dict[str, str] = {}      # device -> problem, after any delay
        self.good: dict[str, float] = {}
        self.warming = False
        self.wrong: set[str] = set()          # these two are set by comparing rooms
        self.stuck: set[str] = set()
        self.kept: dict[str, tuple] = {}
        self.odd: dict[str, int] = {}         # sensor -> model warnings in a row
        self.own: list | dict = {}            # healthy windows of a real node, for its own model

    def devices(self) -> list[str]:
        return list(dict.fromkeys(DEVICE[k] for k in self.expected))

    def _rule(self, k: str, wall: float) -> str | None:
        b = self.buf[k]
        n = SILENT_N.get(k, 3)
        if len(b) >= n and all(v is None for v in list(b)[-n:]):
            return "missing"
        lo, hi = RANGE.get(k, (-math.inf, math.inf))
        if sum(v is not None and not lo <= v <= hi for v in list(b)[-10:]) >= 3:
            return "erratic"
        if k in JUMP:
            v = [x for x in list(b)[-20:] if x is not None]
            d = np.diff(v)
            if len(d) > 4 and int(np.sum((np.abs(d[:-1]) > JUMP[k]) & (np.abs(d[1:]) > JUMP[k]) & (d[:-1] * d[1:] < 0))) >= 4:
                return "erratic"
        if k in STUCK and k in self.same:
            _, since, n = self.same[k]
            if n >= STUCK_N and wall - since >= STUCK_S:
                return "frozen"
        if k in self.stuck:
            return "frozen"
        if k in self.wrong:
            return "wrong"
        gone = [v is None for v in list(b)[-WINDOW:]]
        gaps = sum(b and not a for a, b in zip([False, *gone], gone))      # one long outage counts once
        return "suspect" if gaps >= DROPS else None

    def observe(self, wall: float, msg: dict) -> tuple[dict, list[tuple[str, str | None]]]:
        """Returns the readings worth using and any (device, problem or None) changes."""
        self.warming = bool(msg.get("warm"))
        reading, found = {}, {}
        for k in self.expected:
            v = number(msg.get(k))
            self.buf[k].append(v)
            if v is not None:
                old = self.same.get(k)
                self.same[k] = (v, old[1], old[2] + 1) if old and old[0] == v else (v, wall, 1)
                lo, hi = RANGE.get(k, (-math.inf, math.inf))
                if lo <= v <= hi:
                    reading[k] = v
                    self.kept[k] = (wall, v)
            elif k in self.kept and wall - self.kept[k][0] <= HOLD_S:
                reading[k] = self.kept[k][1]
            dev = DEVICE[k]
            if self.warming and dev in ("gas", "co", "air"):
                continue                      # a heater that is still warming up is not broken
            p = self._rule(k, wall) or ("suspect" if self.odd.get(k, 0) >= 6 else None)
            if p and (dev not in found or RANK.index(p) < RANK.index(found[dev])):
                found[dev] = p
        changes = []
        for dev in self.devices():
            p, was = found.get(dev), self.faults.get(dev)
            if p:
                self.good.pop(dev, None)
                if was is None or RANK.index(p) < RANK.index(was):
                    self.faults[dev] = p
                    changes.append((dev, p))
            elif was and wall - self.good.setdefault(dev, wall) >= FIXED_S:
                del self.faults[dev]
                changes.append((dev, None))
        # A suspicion only asks for a check. A clear fault takes the reading out of use.
        bad = {d for d, p in self.faults.items() if p != "suspect"}
        return {k: v for k, v in reading.items() if DEVICE[k] not in bad}, changes

    def repaired(self, device: str) -> bool:
        """Start this sensor's check-up afresh. Returns whether it had been reported."""
        for k in [k for k in self.expected if DEVICE[k] == device]:
            self.buf[k].clear()
            for d in (self.same, self.kept, self.odd):
                d.pop(k, None)
        self.good.pop(device, None)
        return self.faults.pop(device, None) is not None

    def texture(self, k: str) -> list[float] | None:
        v = list(self.buf.get(k, ()))[-WINDOW:]
        return features(v) if len(v) == WINDOW and None not in v else None


def features(v) -> list[float]:
    """The texture of a signal: jitter, biggest kick, spikiness, repeats. Slow changes cancel out."""
    d = np.diff(np.asarray(v, float), 2)
    s, m = float(d.std()), float(np.abs(d).max())
    return [math.log10(s + 1e-3), math.log10(m + 1e-3), m / (s + 1e-3), float(np.mean(d == 0))]


class Signals:
    """One Isolation Forest per sensor type, trained only on healthy signals."""

    def __init__(self) -> None:
        self.models: dict = {}

    def fit(self, k: str, x) -> "Signals":
        from sklearn.ensemble import IsolationForest
        x = np.asarray(x)
        m = IsolationForest(n_estimators=60, random_state=0).fit(x)
        s = m.score_samples(x)
        self.models[k] = (m, float(s.min() - 0.02), x.min(0), x.max(0), np.ptp(x, 0) * 0.25 + 0.05)
        return self

    def odd(self, k: str, rows) -> list[bool]:
        if k not in self.models or not rows:
            return [False] * len(rows)
        m, limit, lo, hi, slack = self.models[k]
        x = np.asarray(rows)
        # A forest cannot see how far outside the training range a point is, so check that directly too.
        outside = ((x[:, :2] < (lo - slack)[:2]) | (x[:, :2] > (hi + slack)[:2])).any(1)
        return list((m.score_samples(x) < limit) | outside)


def train(samples: int = 500) -> Signals:
    """Healthy signals from ordinary simulated life at several demo speeds. A real node gets its own model instead."""
    from .layout import UNITS
    from .sim.nodes import Simulator

    rows = {k: [] for k in LEARNED}
    for seed, dt in enumerate((1.0, 1.0, 10.0, 60.0)):
        rng, sim = np.random.default_rng(seed), Simulator(lambda t, p: None, seed=seed + 40)
        rooms = {z: RoomHealth(n.zone.room) for z, n in sim.nodes.items()}
        for i in range(samples):
            if i % 25 == 0:
                u = UNITS[int(rng.integers(6))]
                sim.b.set(f"{u}/living", people=int(rng.integers(0, 6)), window=int(rng.random() < 0.4), ac=int(rng.random() < 0.5))
                sim.b.set(f"{u}/bedroom", people=int(rng.integers(0, 3)), window=int(rng.random() < 0.3))
                sim.b.set(f"{u}/kitchen", cook=int(rng.random() < 0.4))
                sim.b.set(f"{u}/bathroom", shower=int(rng.random() < 0.3))
            sim.advance(dt)
            for z, n in sim.nodes.items():
                r = n.read()
                for k in rooms[z].buf:
                    rooms[z].buf[k].append(r.get(k))
            if i > WINDOW and i % 10 == 0:
                for h in rooms.values():
                    for k in LEARNED:
                        if w := h.texture(k):
                            rows[k].append(w)
    out = Signals()
    for k, x in rows.items():
        out.fit(k, x)
    return out
