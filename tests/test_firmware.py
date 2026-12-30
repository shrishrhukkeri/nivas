"""The code that runs on the ESP32 nodes, compiled for this computer and connected to the real hub."""
import json
import random
import shutil
import subprocess

import numpy as np
import pytest

from nivas import audio, l0
from nivas.clock import ManualClock
from nivas.config import ROOT
from nivas.hub import LOUD_DB, Hub

CXX = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
pytestmark = pytest.mark.skipif(not CXX, reason="needs a C++ compiler")


@pytest.fixture(scope="module")
def host(tmp_path_factory):
    exe = tmp_path_factory.mktemp("fw") / "host"
    subprocess.run([CXX, "-std=c++17", "-O1", "-Wall", "-Werror", str(ROOT / "firmware/test/host.cpp"), "-o", str(exe)], check=True)
    return lambda args, data: subprocess.run([str(exe), *args], input=data, capture_output=True, check=True).stdout.decode()


@pytest.mark.parametrize("name", ["co", "lpg"])
def test_node_and_hub_apply_the_same_limits(host, name):
    rng, mine, t, v, rows = random.Random(3), getattr(l0, f"{name}_channel")(), 0.0, 0.0, []
    limits = [0, *((20, 30, 34.9, 35, 40, 99.9, 100, 250) if name == "co" else (300, 599, 600, 799, 800, 900, 1999, 2000, 4000))]
    for _ in range(20000):
        t += rng.choice((0.25, 1, 5))
        v = rng.choice(limits) if rng.random() < (0.008 if name == "co" else 0.06) else v
        rows.append((t, v))
    theirs = host(["l0", name], "".join(f"{t} {v}\n" for t, v in rows).encode()).split()
    ours = [mine.update(v, t) for t, v in rows]
    assert theirs == ours and {"ok", "warning", "critical"} <= set(ours)


# ---- a node on the bench: signal in, messages out -----------------------------------------------------
CLEAN = {"kitchen": 150.0, "bathroom": 400.0, "living": 200.0}
VCC, DIV = {"kitchen": 5000, "bathroom": 3300, "living": 5000}, {"kitchen": 3, "bathroom": 1.5, "living": 3}


def mv(room, ratio):
    """The pin voltage when the sensor's resistance is `ratio` times its clean-air value."""
    load = (VCC[room] - CLEAN[room] * DIV[room]) / (CLEAN[room] * DIV[room]) * ratio
    return VCC[room] / (load + 1) / DIV[room]


def bench(host, room, signal, seconds, extra=()):
    """signal(t) -> resistance ratio, or None for a pulled wire."""
    rng, lines = random.Random(1), []
    for i in range(int(seconds * 20)):
        t = i / 20 + 0.01
        lines += [x for at, x in extra if i / 20 <= at < (i + 1) / 20]
        if i % 5 == 0:
            r = signal(t)
            lines.append(f"S {t:.2f} {0 if r is None else mv(room, r) * rng.uniform(.997, 1.003):.3f} 27 55 1 {40 + rng.random():.2f}")
    out = [x.split(" ", 2) for x in host(["node", room], "\n".join(lines).encode()).splitlines()]
    return [(k, float(t), json.loads(m[0]) if m and k != "buzz" else None) for k, t, *m in out if k != "fan"]


def feed(rows, room):
    ck = ManualClock()
    hub = Hub(ck, lambda t, p: None)
    start, seen = ck.t, []
    hub.on_alert = lambda a: seen.append((round(ck.t - start, 1), a["to"], a["key"]))
    for kind, t, msg in rows:
        if msg is not None:
            ck.t = start + t
            hub.ingest(f"nivas/101/{room}/{kind}", json.dumps(msg).encode())
            hub.tick()
    return hub, seen


def test_first_start_warms_up_calibrates_and_reads_clean_air(host):
    for room, key, lo, hi in (("kitchen", "lpg", 0, 60), ("bathroom", "co", 0, 5), ("living", "co2", 400, 450)):
        rows = [m for k, _, m in bench(host, room, lambda t: 1.0, 260) if k == "telemetry"]
        assert all(m[key] is None and m["warm"] for m in rows[:175]), "it must not guess while the heater is cold"
        assert all(lo <= m[key] <= hi and "warm" not in m for m in rows[-60:]), rows[-1]


@pytest.mark.parametrize("rs, ppm", [(1.6, 200), (0.78, 1000), (0.27, 10000)])
def test_the_kitchen_sensor_follows_the_mq2_datasheet(host, rs, ppm):
    """Rs/R0 for LPG, read from the datasheet's sensitivity figure. Clean air is 9.83."""
    rows = [m for k, _, m in bench(host, "kitchen", lambda t: 1.0 if t < 220 else rs / 9.83, 240) if k == "telemetry"]
    assert rows[-1]["lpg"] == pytest.approx(ppm, rel=0.1)


@pytest.mark.parametrize("room, hazard, leak", [("kitchen", "lpg", 0.055), ("bathroom", "co", 1 / 3)])
def test_a_leak_sounds_the_buzzer_within_a_second_and_calls_help(host, room, hazard, leak):
    rows = bench(host, room, lambda t: leak if 220 <= t < 300 else 1.0, 380)
    alarm = [(t, m["level"]) for k, t, m in rows if k == "alarm"]
    assert [x for _, x in alarm] == ["critical", "ok"] and alarm[0][0] - 220 < 1.0
    assert min(t for k, t, _ in rows if k == "buzz") - 220 < 1.7 and not any(k == "buzz" for k, t, _ in rows if t < 220 or t > alarm[1][0] + 1)
    assert alarm[1][0] - 300 >= 30, "an alarm ends only after 30 s of clean air"
    hub, seen = feed(rows, room)
    at = {k: t for t, to, k in seen if to in ("unit:101", "family:101")}
    assert at[f"{hazard}_critical"] - 220 < 1.0 and 59 <= at[f"help_{hazard}"] - at[f"{hazard}_critical"] <= 62 and "cleared" in at
    assert hub.rooms[f"101/{room}"].hw and not hub.active


def test_a_pulled_wire_is_reported_and_never_ends_an_alarm(host):
    rows = bench(host, "bathroom", lambda t: 1.0 if t < 220 else None, 260)
    hub, seen = feed(rows, "bathroom")
    assert any(k == "fault_missing" and t - 220 < 8 for t, _, k in seen)
    rows = bench(host, "bathroom", lambda t: 1.0 if t < 220 else 1 / 3 if t < 225 else None, 300)
    hub, _ = feed(rows, "bathroom")
    assert hub.active["101", "co"].sensor_doubt and [m["level"] for k, _, m in rows if k == "alarm"] == ["critical"]


def test_a_node_that_restarts_during_a_leak_alarms_again(host):
    """Clean air is kept in flash, so gas already in the room is never taken for clean air."""
    for room, leak in (("kitchen", 0.055), ("bathroom", 1 / 3)):
        v = CLEAN[room] * DIV[room]
        saved = f"B {(VCC[room] - v) / v:.4f} {CLEAN[room]}"
        rows = bench(host, room, lambda t: leak, 90, [(0, saved)])
        alarm = [(t, m["level"]) for k, t, m in rows if k == "alarm"]
        assert [x for _, x in alarm] == ["critical"] and 60 <= alarm[0][0] <= 64, alarm


def test_wiring_that_could_never_reach_the_alarm_level_is_refused(host):
    CLEAN["kitchen"], keep = 1500.0, CLEAN["kitchen"]
    try:
        rows = bench(host, "kitchen", lambda t: 1.0, 230)
    finally:
        CLEAN["kitchen"] = keep
    assert rows[-1][2]["lpg"] is None, "a sensor that cannot protect must say so, not read zero"


def test_gas_lock_holds_the_fan_and_the_hub_can_sound_every_buzzer(host):
    out = host(["node", "living"], b'O 1 {"fan": 1, "ac": 1, "set": 24}\nO 2 {"lock": 1}\nO 3 {"fan": 0}\nO 4 {"lock":0}\nO 5 {"fan":0}\nO 6 not json\n').split("\n")
    assert out[:6] == ["fan 1 0", "fan 1 1", "fan 1 1", "fan 1 0", "fan 0 0", "fan 0 0"]
    rows = bench(host, "living", lambda t: 1.0, 80, extra=[(10, 'O 10 {"buzz": 2}')])
    beeps = [t for k, t, _ in rows if k == "buzz"]
    assert beeps and min(beeps) >= 10 and 45 < max(beeps) <= 56, "it stops by itself if the hub goes quiet"


# ---- sound --------------------------------------------------------------------------------------------
def at16k(raw):
    x = np.frombuffer(raw, "<i2").astype(float)
    return np.fft.irfft(np.fft.rfft(x), len(x) * 2) * 2


@pytest.mark.parametrize("kind, db", [("impact", 104), ("voice", 90), ("alarm", 92)])
def test_a_loud_sound_sends_one_clip_the_hub_understands(host, kind, db):
    rng = np.random.default_rng(1)
    quiet = rng.normal(0, 32768 * 10 ** ((40 - audio.MIC_OFFSET_DB) / 20), 16000 * 7) + 300            # with the microphone's offset
    quiet[48000:48000 + 24000] += at16k(audio.synth(kind, db, rng))
    data = np.clip(quiet, -32768, 32767).astype("<i2").tobytes()
    out = host(["sound"], data).splitlines()
    # half the sample rate carries half the power of white noise, so 40 dB reads as 37
    clips = [bytes.fromhex(x[5:]) for x in out if x.startswith("clip")]
    levels = [float(x[3:]) for x in out if x.startswith("db")]
    assert len(clips) == 1 and abs(levels[1] - 37) < 1.5, (levels, len(clips))
    sound = audio.classify(np.frombuffer(clips[0], ">i2").astype("<i2").tobytes())
    assert abs(sound["db"] - db) <= 3 and sound["label"] == kind, sound
    assert not any(x.startswith("clip") for x in host(["sound", "muted"], data).splitlines()), "its own buzzer is not a loud sound"


def test_a_quiet_room_never_sends_a_clip(host):
    talk = np.random.default_rng(2).normal(0, 32768 * 10 ** ((68 - audio.MIC_OFFSET_DB) / 20), 16000 * 10).astype("<i2").tobytes()
    assert "clip" not in host(["sound"], talk)
    assert f"LOUD_DB = {LOUD_DB}" in (ROOT / "firmware/nivas_node/sound.h").read_text()
