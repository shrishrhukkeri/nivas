"""Building physics: well-mixed zones exchanging air, heat, moisture and gases.

This plays the part of the real world. The hub never reads these values or the
hidden parameters; it only sees what the nodes publish.
"""
import math

import numpy as np

from ..layout import CORRIDORS, DOORS, UNITS, ZONE, ZONES

RHO_CP = 1206.0          # J per m3 K
CO2_PER_PERSON = 0.0052  # L/s, seated adult
IDX = {z.id: i for i, z in enumerate(ZONES)}


def sat_vapour(t):
    """Saturation absolute humidity, g/m3."""
    return 216.7 * 6.112 * np.exp(17.62 * t / (243.12 + t)) / (273.15 + t)


class Building:
    INPUTS = ("people", "met", "window", "fan", "ac", "setpoint", "cook", "shower",
              "co_src", "lpg_src", "co_vent", "lpg_vent", "pm_src", "voc_src")

    def __init__(self, seed: int = 7, outdoor: dict | None = None) -> None:
        rng = np.random.default_rng(seed)
        n = len(ZONES)
        self.v = np.array([z.volume for z in ZONES])
        self.outdoor = {"t": 31.0, "rh": 60.0, "co2": 425.0, "pm": 32.0, "voc": 40.0} | (outdoor or {})
        # Hidden parameters, different in every room.
        self.ach = rng.uniform(0.35, 0.75, n)
        self.ach_window = rng.uniform(4.0, 7.5, n)
        self.ua = rng.uniform(0.9, 1.5, n) * self.v
        self.um = rng.uniform(5.0, 8.0, n) * self.v
        self.c_air = RHO_CP * self.v * 3.0
        self.c_mass = self.c_air * 45.0
        self.q = np.zeros((n, n))
        self.door = {}
        for u in UNITS:
            for a, b in DOORS:
                self.set_door(f"{u}/{a}", f"{u}/{b}", b != "bathroom")
            self._link(f"{u}/living", f"C{u[0]}/corridor", 9.0)
        for a, b in zip(CORRIDORS, CORRIDORS[1:]):
            self._link(f"{a}/corridor", f"{b}/corridor", 90.0)
        self.u = {k: np.zeros(n) for k in self.INPUTS}
        self.u["met"][:] = 1.0
        self.u["setpoint"][:] = 24.0
        self.t = np.full(n, self.outdoor["t"] - 3.0) + rng.normal(0, 0.3, n)
        self.tm = self.t.copy()
        self.w = 0.55 * sat_vapour(self.t)
        self.co2 = np.full(n, 520.0) + rng.normal(0, 25, n)
        self.pm = np.full(n, 24.0)
        self.voc = np.full(n, 50.0)
        self.co = np.full(n, 0.5)
        self.lpg = np.zeros(n)
        self.ac_wh = np.zeros(n)

    def _link(self, a: str, b: str, m3h: float) -> None:
        i, j = IDX[a], IDX[b]
        self.q[i, j] = self.q[j, i] = m3h / 3600.0

    def set_door(self, a: str, b: str, is_open: bool) -> None:
        self.door[a, b] = is_open
        self._link(a, b, 160.0 if is_open else 5.0)

    def set(self, zone: str, **kw) -> None:
        for k, val in kw.items():
            self.u[k][IDX[zone]] = val

    def get(self, zone: str) -> dict:
        i = IDX[zone]
        return {"t": self.t[i], "rh": float(np.clip(100 * self.w[i] / sat_vapour(self.t[i]), 5, 99)),
                "co2": self.co2[i], "pm": self.pm[i], "voc": self.voc[i], "co": self.co[i], "lpg": self.lpg[i]}

    def step(self, dt: float) -> None:
        n = max(1, math.ceil(dt / 5.0))
        for _ in range(n):
            self._euler(dt / n)

    def _euler(self, h: float) -> None:
        u, v, o = self.u, self.v, self.outdoor
        q_out = v * (self.ach + self.ach_window * u["window"]) / 3600.0
        q_sum = self.q.sum(1)

        def mix(c, c_out, src=0.0):
            return c + h * (self.q @ c - q_sum * c + q_out * (c_out - c) + src) / v

        burn = u["cook"]
        people = u["people"] * u["met"]
        to_ppm = 1000.0  # (L/s) / m3 -> ppm/s
        self.co2 = mix(self.co2, o["co2"], (people * CO2_PER_PERSON + burn * 0.045) * to_ppm)
        self.co = mix(self.co, 0.3, (u["co_src"] + burn * 0.00006) * to_ppm)
        self.lpg = np.maximum(0, mix(self.lpg, 0.0, u["lpg_src"] * to_ppm))
        self.co += u["co_vent"] * h / 8.0 * (0.3 - self.co)          # airing the flat after a leak is fixed
        self.lpg -= u["lpg_vent"] * h / 8.0 * self.lpg
        self.pm = mix(self.pm, o["pm"], u["pm_src"] + burn * 6.0 - 0.00008 * self.pm * v)
        self.voc = mix(self.voc, o["voc"], u["voc_src"] + burn * 5.0 + people * 0.12 + u["lpg_src"] * 60)
        # Heat
        over = np.clip(self.t - u["setpoint"], 0, 3)
        cool = u["ac"] * np.clip(over * 2200.0, 0, 3500.0)
        self.ac_wh += cool / 3.4 * h / 3600.0
        heat = (people * 75.0 + burn * 700.0 + u["shower"] * 250.0 - cool
                + self.ua * (o["t"] - self.t) + self.um * (self.tm - self.t)
                + RHO_CP * (self.q @ self.t - q_sum * self.t + q_out * (o["t"] - self.t)))
        self.tm = self.tm + h * self.um * (self.t - self.tm) / self.c_mass
        self.t = self.t + h * heat / self.c_air
        # Moisture
        w_out = o["rh"] / 100 * sat_vapour(o["t"])
        dry = cool / 3500.0 * 0.45 * np.clip((self.w - 9.5) / 6, 0, 1)
        self.w = mix(self.w, w_out, people * 0.016 + burn * 0.12 + u["shower"] * 0.45 - dry)
        self.w = np.minimum(self.w, 0.98 * sat_vapour(self.t))


__all__ = ["Building", "IDX", "ZONE", "sat_vapour"]
