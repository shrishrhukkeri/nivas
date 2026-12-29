"""Keeps the trained fault and anomaly models, so a small computer does not train them again at every start.

    python -m nivas.trained      train now, for example while installing
"""
import hashlib
import logging
import pickle
from pathlib import Path

import sklearn

from . import anomaly, config, health

HERE = Path(__file__).parent
MADE_FROM = ("health.py", "anomaly.py", "hub.py", "layout.py", "sim/nodes.py", "sim/physics.py")


def _file() -> Path:
    """A new name whenever the code behind the models changes, so an old model is never used."""
    h = hashlib.sha256(sklearn.__version__.encode())
    for name in MADE_FROM:
        h.update((HERE / name).read_bytes())
    return config.DATA / f"models-{h.hexdigest()[:12]}.pkl"


def load():
    """(signals, anomaly), from this computer's own data folder if they are there."""
    f = _file()
    try:
        return pickle.loads(f.read_bytes())
    except FileNotFoundError:
        pass
    except Exception as e:      # a damaged file only costs the time to train again
        logging.getLogger("nivas").warning("models: training again (%s)", type(e).__name__)
    made = health.train(), anomaly.train()
    try:
        config.DATA.mkdir(parents=True, exist_ok=True)
        for old in config.DATA.glob("models-*.pkl"):
            old.unlink()
        part = f.with_suffix(".part")
        part.write_bytes(pickle.dumps(made))
        part.replace(f)
    except OSError as e:
        logging.getLogger("nivas").warning("models: not kept (%s)", type(e).__name__)
    return made


if __name__ == "__main__":
    load()
    print("ready:", _file().name)
