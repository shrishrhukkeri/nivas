"""Live twin: one CO2 balance per room, learned only from what the sensors report.

    dC/dt = a (C_out - C) + g

`a` is fresh air per hour and `g` is the CO2 people add (ppm per hour). Over a
short window both are steady, so C follows an exponential towards a level Css.
We scan `a`, solve the rest by least squares, and keep what the room has taught
us about `a` separately for window open and closed. Nothing measures the
window itself: how fast the air clears tells us which of the two it is.
"""
import math

import numpy as np

CO2_OUT = 425.0
PERSON_LPH = 18.7
_GRID = np.exp(np.linspace(math.log(0.2), math.log(15), 60))


class RoomTwin:
    PRIOR = {0: 0.8, 1: 5.5}  # air changes per hour before anything is learned
    LIMIT = {0: (math.log(0.2), math.log(1.8)), 1: (math.log(2.5), math.log(15))}

    def __init__(self, volume: float) -> None:
        self.volume = volume
        self.log_a = {k: math.log(v) for k, v in self.PRIOR.items()}
        self.confidence = {0: 10.0, 1: 10.0}
        self.a, self.g, self.now, self.window = self.PRIOR[0], 0.0, None, 0
        self.noise = 15.0
        self.told: tuple | None = None

    def tell(self, window: int, at: float) -> None:
        """The resident said they opened or closed it. A strong hint for 15 minutes, not a fact."""
        self.window, self.told = window, (window, at)

    def update(self, t: np.ndarray, c: np.ndarray) -> None:
        """t in seconds (oldest first), c in ppm. There is no window sensor, so the window is inferred."""
        if len(c) < 6 or t[-1] - t[0] < 120:
            if len(c):
                self.now = float(c[-1])
            self.a = math.exp(self.log_a[self.window])
            return
        fit = self._fit(t, c)
        recent = t >= t[-1] - 300
        if fit["rms"] > 1.6 * self.noise and recent.sum() >= 6:      # something changed part-way, so trust the last 5 minutes
            fit = self._fit(t[recent], c[recent])
        self.a, self.g, self.now, self.window = fit["a"], fit["g"], fit["now"], fit["window"]
        w, swing = self.window, abs(float(c[-1] - c[0]))
        if swing > 60:                                              # only a moving signal teaches us anything
            rate = min(0.08, swing / 4000)
            lo, hi = self.LIMIT[w]
            self.log_a[w] = min(hi, max(lo, self.log_a[w] + rate * (math.log(self.a) - self.log_a[w])))
            self.confidence[w] = min(30.0, self.confidence[w] + 0.1)

    def _fit(self, t: np.ndarray, c: np.ndarray) -> dict:
        h = (t - t[0]) / 3600.0
        e = np.exp(-np.outer(_GRID, h))                       # grid x time
        x = 1 - e
        n = len(h)
        # Fit c = c0 * e + css * x for every a at once.
        see, sxx, sex = (e * e).sum(1), (x * x).sum(1), (e * x).sum(1)
        sey, sxy = e @ c, x @ c
        det = see * sxx - sex ** 2 + 1e-12
        c0 = (sey * sxx - sxy * sex) / det
        css = (see * sxy - sex * sey) / det
        sse = ((c - (c0[:, None] * e + css[:, None] * x)) ** 2).sum(1)
        g = _GRID * (css - CO2_OUT)
        # The room is either shut or open. Whichever explains the readings better wins, with a slight pull to stay put.
        pull = []
        for w in (0, 1):
            p = min(self.confidence[w], 30.0) * (np.log(_GRID) - self.log_a[w]) ** 2 / (2 * 0.45 ** 2) + 3.0 * (w != self.window)
            if self.told and t[-1] - self.told[1] < 900:
                p = p + 6.0 * (w != self.told[0])
            pull.append(p)
        negative = np.where(g < 0, (g / 60.0) ** 2, 0.0)       # people do not absorb CO2
        cost = sse / (2 * self.noise ** 2 * max(1.0, n / 24)) + np.minimum(*pull) + negative
        k = int(np.argmin(cost))
        return {"a": float(_GRID[k]), "g": max(0.0, float(g[k])), "now": float(c0[k] * e[k, -1] + css[k] * x[k, -1]),
                "window": int(pull[1][k] < pull[0][k]), "rms": math.sqrt(float(sse[k]) / n)}

    def forecast(self, minutes: float, *, window: int | None = None, g: float | None = None) -> float | None:
        if self.now is None:
            return None
        a = self.a if window in (None, self.window) else math.exp(self.log_a[window])
        css = CO2_OUT + (self.g if g is None else g) / a
        return css + (self.now - css) * math.exp(-a * minutes / 60)

    def minutes_to(self, target: float, *, window: int | None = None) -> int | None:
        """Minutes until CO2 falls to `target`, or None if it will not within two hours."""
        for m in range(0, 121):
            c = self.forecast(m, window=window)
            if c is not None and c <= target:
                return m
        return None

    def people(self) -> float:
        return self.g * self.volume / 1000.0 / PERSON_LPH


def occupancy_band(people: float, present: bool) -> str:
    if not present:
        return "empty"
    return "3+" if people >= 3.0 else "1-2"
