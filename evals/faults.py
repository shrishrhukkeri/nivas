"""False fault reports on healthy sensors, and time to notice injected faults. Simulation.

Run one part per process:  python evals/faults.py quiet 0   |   python evals/faults.py faults 0
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nivas import health  # noqa: E402
from nivas.clock import ManualClock  # noqa: E402
from nivas.hub import Hub  # noqa: E402
from nivas.layout import UNITS  # noqa: E402
from nivas.scenes import switch  # noqa: E402
from nivas.sim.nodes import Simulator  # noqa: E402

CASES = [(r, s, h) for r, s in (("living", "co2"), ("living", "t"), ("bedroom", "t"), ("kitchen", "lpg"), ("bathroom", "co")) for h in ("missing", "noisy", "loose")] \
    + [("kitchen", "lpg", "frozen"), ("living", "co2", "frozen"), ("bathroom", "t", "frozen"), ("bedroom", "t", "offset"), ("kitchen", None, "node down")]


def world(seed, signals):
    ck, box = ManualClock(), {}
    hub = Hub(ck, lambda t, p: box["s"].command(t, p))
    box["s"] = sim = Simulator(hub.ingest, seed=seed)
    hub.signals = signals
    return ck, hub, sim


def life(rng, sim):
    u = UNITS[int(rng.integers(6))]
    sim.b.set(f"{u}/living", people=int(rng.integers(0, 6)), window=int(rng.random() < 0.4), ac=int(rng.random() < 0.5))
    sim.b.set(f"{u}/bedroom", people=int(rng.integers(0, 3)), window=int(rng.random() < 0.3))
    sim.b.set(f"{u}/kitchen", cook=int(rng.random() < 0.4))
    sim.b.set(f"{u}/bathroom", shower=int(rng.random() < 0.3))


if __name__ == "__main__":
    part, seed = sys.argv[1], int(sys.argv[2])
    signals, rng = health.train(), np.random.default_rng(seed + 900)
    if part == "quiet":
        ck, hub, sim = world(seed + 300, signals)
        for i in range(6 * 3600):
            if i % 300 == 0:
                life(rng, sim)
            ck.advance(1), sim.advance(1), sim.poll(ck.sim(), True), hub.tick()
        bad = [(a["key"], a["params"]) for a in hub.alerts if a["to"] == "manager" and a["key"].startswith("unit_")]
        print(json.dumps({"seed": seed, "node_hours": 6 * 27, "false_faults": len(bad), "which": bad[:5]}))
    else:
        out = {}
        for n, (room, sensor, how) in enumerate(CASES):
            ck, hub, sim = world(seed * 100 + n, signals)
            for i in range(420):
                if i == 60:
                    node, start = sim.nodes[f"201/{room}"], ck.wall()
                    if sensor:
                        node.broken.update({s: how for s in (("t", "rh") if sensor == "t" else (sensor,))})   # one chip
                    else:
                        node.online = False
                    if (room, how) == ("bathroom", "frozen"):
                        switch(sim, "201", "heat", True)            # a stuck thermometer shows once the flat changes
                ck.advance(1), sim.advance(1), sim.poll(ck.sim(), True), hub.tick()
                hit = next((a for a in hub.alerts if a["to"] == "manager" and a["params"]["unit"] == "201" and a["params"]["room"] == room), None)
                if hit:
                    break
            out[f"{room} {sensor or ''} {how}"] = round(hit["wall"] - start) if hit else None
        print(json.dumps({"seed": seed, "seconds": out}))
