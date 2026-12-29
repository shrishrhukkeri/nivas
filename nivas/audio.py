"""Loud-sound labelling on the Pi. A clip is analysed in memory and dropped.

Only the label and level are kept. There is no speech recognition here and
nothing is written to disk or sent on.
"""
import numpy as np

RATE = 8000
MIC_OFFSET_DB = 120.0  # INMP441: -26 dBFS at 94 dB SPL
LABELS = ("alarm", "impact", "voice", "noise")


def level_db(pcm: np.ndarray) -> float:
    """Loudest 125 ms of the clip, in approximate dB SPL."""
    x = pcm.astype(np.float64) / 32768.0
    n = RATE // 8
    frames = x[: len(x) // n * n].reshape(-1, n) if len(x) >= n else x[None, :]
    rms = np.sqrt((frames ** 2).mean(1).max() + 1e-12)
    return float(20 * np.log10(rms) + MIC_OFFSET_DB)


def classify(raw: bytes) -> dict | None:
    pcm = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2")
    if len(pcm) < RATE // 4:
        return None
    db = level_db(pcm)
    x = pcm.astype(np.float64)
    x -= x.mean()
    n = 512
    frames = x[: len(x) // n * n].reshape(-1, n)
    energy = (frames ** 2).sum(1)
    loud = frames[energy > 0.25 * energy.max()]
    spec = (np.abs(np.fft.rfft(loud * np.hanning(n), axis=1)) ** 2).mean(0) + 1e-9
    freq = np.fft.rfftfreq(n, 1 / RATE)
    total = spec.sum()
    peak = int(spec[3:].argmax()) + 3
    tonal = spec[max(0, peak - 2): peak + 3].sum() / total
    flat = float(np.exp(np.log(spec[3:]).mean()) / spec[3:].mean())
    k = int(energy.argmax())
    burst = energy[k: k + 4].sum() / (energy.sum() + 1e-9)
    if tonal > 0.6 and 1800 <= freq[peak] <= 3900:
        label = "alarm"
    elif burst > 0.75:
        label = "impact"
    elif flat < 0.12 and 120 <= freq[peak] <= 2500:
        label = "voice"
    else:
        label = "noise"
    return {"db": round(db), "label": label}


def synth(kind: str, db: float, rng: np.random.Generator, seconds: float = 1.5) -> bytes:
    """Test sounds for virtual nodes and the test suite."""
    n = int(RATE * seconds)
    t = np.arange(n) / RATE
    if kind == "alarm":
        x = np.sin(2 * np.pi * 3100 * t) * ((t * 5 % 1) < 0.6)
    elif kind == "impact":
        x = rng.normal(0, 1, n) * np.exp(-np.maximum(0, t - 0.3) / 0.05) * (t >= 0.3)
    elif kind == "voice":
        f0 = 320 + 60 * np.sin(2 * np.pi * 5 * t)
        ph = 2 * np.pi * np.cumsum(f0) / RATE
        x = sum(np.sin(k * ph) * a for k, a in ((1, .5), (2, 1), (3, .8), (4, .4))) * (0.6 + 0.4 * np.sin(2 * np.pi * 2 * t))
    else:
        x = rng.normal(0, 1, n)
    x = x + rng.normal(0, 0.01, n)
    m = RATE // 8
    rms = np.sqrt((x[: n // m * m].reshape(-1, m) ** 2).mean(1).max())
    x = x / rms * 10 ** ((db - MIC_OFFSET_DB) / 20)
    return (np.clip(x, -1, 1) * 32767).astype("<i2").tobytes()
