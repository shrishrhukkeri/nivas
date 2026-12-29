"""How well the MQ-135 estimate supports the forecast and the people range, in simulation.

Run one seed per process:  python evals/sensing.py 0 [raw]
"raw" adds the drift, spread and fume reaction of an uncalibrated MQ-135.
"""
import json
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nivas.clock import ManualClock  # noqa: E402
from nivas.hub import Hub  # noqa: E402
from nivas.sim.nodes import Simulator  # noqa: E402
from nivas.sim.physics import IDX  # noqa: E402


RAW = "raw" in sys.argv


def world(seed):
    ck, box = ManualClock(), {}
    hub = Hub(ck, lambda t, p: box["s"].command(t, p))
    box["s"] = sim = Simulator(hub.ingest, seed=seed, raw_mq=RAW)
    return ck, hub, sim


def occupancy(seed):
    """0 to 5 people, window shut and open. The hub has no window sensor, so this is the hard case."""
    right, total = [0, 0], [0, 0]
    for n in range(6):
        for window in (0, 1):
            ck, hub, sim = world(seed * 10 + n)
            for z in ("101/living", "101/bedroom"):
                sim.b.set(z, people=0)
            sim.b.set("101/living", people=n, window=window)
            for k in range(700):
                ck.advance(10), sim.advance(10), sim.poll(ck.sim(), True), hub.tick()
                if k in (240, 400, 699):
                    right[window] += hub.occupancy("101") == ("empty" if n == 0 else "1-2" if n < 3 else "3+")
                    total[window] += 1
    return right, total


def forecast(seed):
    """Random evenings. A window is scored only if nobody moved or touched the window during it."""
    rng = np.random.default_rng(seed)
    ck, hub, sim = world(seed + 50)
    zones, pending, twin, same, seen = ["101/living", "201/living", "301/living"], [], [], [], []
    changed = dict.fromkeys(zones, 0.0)
    for k in range(2400):
        now = ck.sim()
        for z in zones:
            if rng.random() < 1 / 240:
                sim.b.set(z, people=int(rng.integers(0, 5)), window=int(rng.random() < 0.3))
                changed[z] = now
        ck.advance(15), sim.advance(15), sim.poll(ck.sim(), True), hub.tick()
        now = ck.sim()
        if k > 80 and k % 20 == 0:
            pending += [(now, z, hub.rooms[z].twin.forecast(15), hub.rooms[z].last["co2"]) for z in zones]
        while pending and now - pending[0][0] >= 900:
            at, z, guess, before = pending.pop(0)
            if now - changed[z] >= 900 and hub.rooms[z].last["co2"] > 550:      # near-outdoor air looks the same either way
                seen.append(hub.rooms[z].twin.window == int(sim.b.u["window"][IDX[z]]))
            if changed[z] < at:
                actual = hub.rooms[z].last["co2"]
                twin.append(abs(guess - actual) / actual)
                same.append(abs(before - actual) / actual)
    return twin, same, seen


if __name__ == "__main__":
    s = int(sys.argv[1])
    (r, n), (a, b, w) = occupancy(s), forecast(s)
    print(json.dumps({"seed": s, "raw": RAW, "band_right_shut_open": r, "band_total_shut_open": n, "n": len(a), "twin_mape": round(100 * float(np.mean(a)), 2), "nochange_mape": round(100 * float(np.mean(b)), 2), "window_right": int(sum(w)), "window_total": len(w)}))
