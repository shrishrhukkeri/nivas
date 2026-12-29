"""Virtual ESP32 nodes. They speak exactly the same messages as the firmware."""
import json

import numpy as np

from .. import l0
from ..audio import synth
from ..layout import UNITS, ZONES
from .physics import IDX, Building, sat_vapour

SENSORS = {
    "living": ("t", "rh", "co2", "pir", "db"),
    "bedroom": ("t", "rh", "co2", "pir", "db"),
    "kitchen": ("t", "rh", "lpg"),
    "bathroom": ("t", "rh", "co"),
    "corridor": ("co", "lpg", "pir"),
}
SIGMA = {"t": 0.15, "rh": 0.6, "co2": 14.0, "co": 0.5, "lpg": 8.0, "db": 1.2}


DHT = {"t": (0, 50), "rh": (20, 95)}
CO2_FRESH, MQ_FUMES = 425.0, 1.5


class VirtualNode:
    def __init__(self, zone, building: Building, publish, seed: int, raw_mq: bool = False) -> None:
        self.zone, self.b, self.publish = zone, building, publish
        self.rng = np.random.default_rng(seed)
        self.co, self.lpg = l0.co_channel(), l0.lpg_channel()
        self.sent = {"co": "ok", "lpg": "ok"}
        self.online, self.locked, self.seq = True, False, 0
        self.dht_error = {"t": self.rng.uniform(-2, 2), "rh": self.rng.uniform(-5, 5)}
        self.broken: dict[str, str] = {}   # sensor -> missing, frozen, noisy, loose or offset
        self._held: dict[str, float] = {}
        self.interference = 0.0    # extra MQ reading from sprays or cooking vapour
        self.ambient_db = 38.0
        self.raw_mq = raw_mq       # True adds uncalibrated MQ-135 and DHT11 error, for the evaluation
        self.mq_gain, self.mq_offset = self.rng.uniform(0.85, 1.15), self.rng.uniform(-25, 25)

    def topic(self, kind: str) -> str:
        return f"nivas/{self.zone.unit}/{self.zone.room}/{kind}"

    def read(self) -> dict:
        truth, i = self.b.get(self.zone.id), IDX[self.zone.id]
        people = self.b.u["people"][i]
        out = {}
        for s in SENSORS[self.zone.room]:
            if s == "pir":
                v = int(people > 0)
            elif s == "db":
                v = self.ambient_db + 6 * min(people, 3) + self.rng.normal(0, SIGMA["db"])
            else:
                v = truth[s] + self.rng.normal(0, SIGMA[s])
                if s == "co2" and self.raw_mq:      # reacts to fumes and LPG too
                    v = CO2_FRESH + self.mq_gain * (v - CO2_FRESH) + self.mq_offset + MQ_FUMES * max(0.0, truth["voc"] - 50)
                if s == "lpg":
                    v += self.interference + self.b.u["cook"][i] * 90
                v = max(0.0, v)
                if s in DHT:               # a DHT11 reads whole numbers within its range
                    v += self.dht_error[s] if self.raw_mq else 0
                    v = float(np.clip(round(v), *DHT[s]))
            v = self._break(s, v)
            out[s] = v if v is None or isinstance(v, int) else round(float(v), 2)
        return out

    def _break(self, s: str, v):
        how = self.broken.get(s)
        if how is None:
            self._held.pop(s, None)
            return v
        if how == "missing":
            return None
        if how == "frozen":
            return self._held.setdefault(s, v)
        if how == "noisy":                     # garbage from a dying sensor
            lo, hi = {"t": (-20, 85), "rh": (0, 100), "co2": (0, 5000), "co": (0, 90), "lpg": (0, 1900)}[s]
            return self.rng.uniform(lo, hi)
        if how == "loose":                     # a wire that jumps now and then
            if s in DHT:                       # a DHT11 checks its own data, so a bad wire drops readings
                return None if self.rng.random() < 0.35 else v
            return v + (self.rng.normal(0, {"co2": 120, "co": 12, "lpg": 150}[s]) if self.rng.random() < 0.4 else 0)
        return v + {"t": 18, "rh": 0, "co2": 0, "co": 0, "lpg": 0}[s]

    def safety(self, t: float) -> dict:
        """Runs four times a second, like the firmware's safety loop."""
        r = self.read()
        for name, channel in (("co", self.co), ("lpg", self.lpg)):
            if r.get(name) is not None:
                level = channel.update(r[name], t)
                if level != self.sent[name] and self.online:
                    self.sent[name] = level
                    self._pub("alarm", {"hazard": name, "level": level, "value": r[name], "seq": self.seq})
        return r

    def telemetry(self, reading: dict) -> None:
        if not self.online:
            return
        self.seq += 1
        self.publish(self.topic("telemetry"), self.packet(reading))

    def packet(self, reading: dict) -> bytes:
        return json.dumps(reading | {
            "seq": self.seq, "hw": 0,
            "lv": {k: c.level for k, c in (("co", self.co), ("lpg", self.lpg)) if k in reading}}).encode()

    def _pub(self, kind: str, payload: dict) -> None:
        self.publish(self.topic(kind), json.dumps(payload).encode())

    def sound(self, kind: str, db: float) -> None:
        if self.online:
            self.publish(self.topic("clip"), synth(kind, db, self.rng))

    def command(self, cmd: dict) -> None:
        if not self.online:
            return                 # no power, so it hears nothing; the hub repeats its orders when it returns
        i = IDX[self.zone.id]
        if "lock" in cmd:
            self.locked = bool(cmd["lock"])
        if self.locked and any(k in cmd for k in ("fan", "ac", "set")):
            return
        for key, field in (("fan", "fan"), ("ac", "ac"), ("set", "setpoint"), ("window", "window")):
            if key in cmd:
                self.b.u[field][i] = cmd[key]


class Simulator:
    """Building plus its nodes. `skip` holds zones where a real ESP32 is live."""

    def __init__(self, publish, seed: int = 7, outdoor: dict | None = None, raw_mq: bool = False) -> None:
        self._publish, self.seed, self.outdoor, self.raw_mq = publish, seed, outdoor, raw_mq
        self.skip: set[str] = set()
        self.on_switch = lambda unit: None      # someone in the flat used the fan or AC switch
        self.reset()

    def reset(self) -> None:
        self.b = Building(self.seed, self.outdoor)
        self.nodes = {z.id: VirtualNode(z, self.b, self._publish, self.seed * 100 + i, self.raw_mq) for i, z in enumerate(ZONES)}
        self.plan: list[tuple[float, callable]] = []
        self.t = 0.0
        self.scenes: dict[str, set] = {u: set() for u in UNITS}      # what the Lab has switched on, per flat
        self.cool, self.gas_turn, self._turn, self.before = {}, {}, 0, {}
        self.home()
        self.base = {k: v.copy() for k, v in self.b.u.items()}

    @staticmethod
    def index(unit: str, room: str) -> int:
        return IDX[f"{unit}/{room}"]

    def turn(self) -> int:
        self._turn += 1
        return self._turn

    def home(self) -> None:
        """An ordinary evening."""
        for zone, n in {"101/living": 2, "102/living": 1, "201/bedroom": 1, "202/living": 2, "301/living": 1}.items():
            self.b.set(zone, people=n)
        for u in ("101", "201", "301"):
            self.b.set(f"{u}/living", ac=1, setpoint=24)
        for u in ("102", "202"):
            self.b.set(f"{u}/living", window=1, fan=1)
        self.b.set("302/living", fan=1)

    def take_over(self, zone: str, r: dict) -> None:
        """A real node has joined. Its room is no longer simulated, and simulated rooms next door start from its climate."""
        self.skip.add(zone)
        self.follow(zone, r)
        i = IDX[zone]
        for z in ZONES:
            j = IDX[z.id]
            if z.unit == self.nodes[zone].zone.unit and z.id not in self.skip:
                for f in ("t", "tm", "w", "co2") if "co2" in r else ("t", "tm", "w"):
                    getattr(self.b, f)[j] = getattr(self.b, f)[i]

    def follow(self, zone: str, r: dict) -> None:
        """Keep the simulated copy of a real room at what its sensors say, so air drifting next door is realistic."""
        i, b = IDX[zone], self.b
        if r.get("t") is not None and r.get("rh") is not None:
            b.t[i] = b.tm[i] = r["t"]
            b.w[i] = r["rh"] / 100 * sat_vapour(r["t"])
        for k in ("co2", "co", "lpg"):
            if r.get(k) is not None:
                getattr(b, k)[i] = r[k]
        for k in ("people", "cook", "shower", "co_src", "lpg_src"):
            b.u[k][i] = self.base[k][i] = 0

    def schedule(self, delay: float, fn) -> None:
        self.plan.append((self.t + delay, fn))

    def advance(self, dt: float) -> None:
        end = self.t + dt
        while True:
            due = sorted((p for p in self.plan if p[0] <= end), key=lambda p: p[0])
            if not due:
                break
            when, fn = due[0]
            self.plan.remove(due[0])
            if when > self.t:
                self.b.step(when - self.t)
                self.t = when
            fn(self)
        if end > self.t:
            self.b.step(end - self.t)
            self.t = end

    def poll(self, t: float, telemetry: bool) -> None:
        for zid, node in self.nodes.items():
            if zid in self.skip:
                continue
            r = node.safety(t)
            if telemetry:
                node.telemetry(r)

    def command(self, topic: str, payload: bytes) -> None:
        _, unit, room, kind = topic.split("/")
        node = self.nodes.get(f"{unit}/{room}")
        if kind == "cmd" and node:
            node.command(json.loads(payload))
