"""Two clocks. `wall` is real time and drives every safety timer.
`sim` can run faster than real time so a demo can show an hour in a minute."""
import time


class Clock:
    def __init__(self) -> None:
        self.speed = 1.0
        self._w0 = time.monotonic()
        self._s0 = time.time()

    def wall(self) -> float:
        return time.monotonic()

    def sim(self) -> float:
        return self._s0 + (time.monotonic() - self._w0) * self.speed

    def set_speed(self, speed: float) -> None:
        self._s0, self._w0 = self.sim(), time.monotonic()
        self.speed = float(speed)


class ManualClock(Clock):
    """Deterministic clock for tests and KPI runs."""

    def __init__(self, start: float = 1_767_000_000.0) -> None:
        self.t = start
        self.speed = 1.0

    def wall(self) -> float:
        return self.t

    def sim(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt
