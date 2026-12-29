"""L0 hard safety limits. This is the same logic the ESP32 firmware runs
(firmware/nivas_node/l0.h). Keep the two in step: tests/test_firmware.py runs both and compares them."""

CO_CRITICAL = 100.0      # ppm, one reading
CO_WARNING = 35.0        # ppm, held for CO_WARNING_S
CO_WARNING_S = 300.0
CO_CLEAR = 30.0
LPG_CRITICAL = 2000.0    # ppm, LPG_SAMPLES readings in a row
LPG_WARNING = 800.0      # ppm, held for LPG_WARNING_S
LPG_WARNING_S = 10.0
LPG_CLEAR = 600.0
LPG_SAMPLES = 3
CLEAR_S = 30.0


class Channel:
    """One gas channel. Goes up at once, comes down only after CLEAR_S below the clear level."""

    def __init__(self, critical, warning, warning_s, clear, samples):
        self.critical, self.warning, self.warning_s = critical, warning, warning_s
        self.clear, self.samples = clear, samples
        self.level = "ok"
        self._n = 0
        self._warn_since = None
        self._clear_since = None

    def update(self, value: float, t: float) -> str:
        self._n = self._n + 1 if value >= self.critical else 0
        if value >= self.warning:
            self._warn_since = t if self._warn_since is None else self._warn_since
        else:
            self._warn_since = None
        if self._n >= self.samples:
            self.level = "critical"
        elif self.level == "ok" and self._warn_since is not None and t - self._warn_since >= self.warning_s:
            self.level = "warning"
        if value < self.clear:
            self._clear_since = t if self._clear_since is None else self._clear_since
            if self.level != "ok" and t - self._clear_since >= CLEAR_S:
                self.level = "ok"
        else:
            self._clear_since = None
        return self.level


def co_channel() -> Channel:
    return Channel(CO_CRITICAL, CO_WARNING, CO_WARNING_S, CO_CLEAR, 1)


def lpg_channel() -> Channel:
    return Channel(LPG_CRITICAL, LPG_WARNING, LPG_WARNING_S, LPG_CLEAR, LPG_SAMPLES)
