"""Every kind of node and sensor failure must be noticed, explained and handled safely."""
import asyncio
import json

import pytest

from nivas import health, text
from nivas.ai import story
from nivas.ai.copilot import template
from nivas.scenes import switch
from test_scenes import World


@pytest.fixture(scope="module")
def signals():
    return health.train()


@pytest.fixture
def w(signals):
    w = World()
    w.hub.signals = signals
    return w


def first(w, to, *keys):
    return next(((t, key) for t, who, key in w.alerts if who == to and key in keys), None)


@pytest.mark.parametrize("room,sensor,how,key,within", [
    ("kitchen", "lpg", "missing", "fault_missing", 5), ("bathroom", "co", "missing", "fault_missing", 5),
    ("living", "co2", "missing", "fault_missing", 5), ("living", "pir", "missing", "fault_missing", 5),
    ("bedroom", "t", "missing", "fault_missing", 10), ("living", "db", "missing", "fault_missing", 5),
    ("living", "co2", "noisy", "fault_erratic", 20), ("bedroom", "t", "noisy", "fault_erratic", 20),
    ("kitchen", "lpg", "noisy", "fault_erratic", 20), ("bathroom", "rh", "noisy", "fault_erratic", 20),
    ("kitchen", "lpg", "frozen", "fault_frozen", 130), ("living", "co2", "frozen", "fault_frozen", 130),
    ("bedroom", "t", "offset", "fault_wrong", 90),
])
def test_rules_catch_clear_faults(w, room, sensor, how, key, within):
    w.sim.nodes[f"201/{room}"].broken[sensor] = how
    w.run(within + 5)
    hit = first(w, "unit:201", key)
    assert hit and hit[0] <= within
    assert first(w, "manager", "unit_fault")
    device = health.DEVICE[sensor]
    assert w.hub.devices("201")[room]["sensors"][device] == key[6:]
    if sensor in ("t", "rh", "co2"):
        assert sensor not in w.hub.rooms[f"201/{room}"].last            # garbage never reaches the twin or advice
    assert not [a for a in w.alerts if a[1] == "unit:102"]              # nobody else is bothered


@pytest.mark.parametrize("room,sensor", [("living", "co2"), ("bedroom", "co2"), ("bathroom", "co"), ("kitchen", "lpg")])
def test_ai_catches_a_loose_wire_the_rules_miss(w, room, sensor):
    w.sim.nodes[f"201/{room}"].broken[sensor] = "loose"
    w.run(240)
    assert w.hub.devices("201")[room]["sensors"][health.DEVICE[sensor]] != "ok"


def test_without_ai_a_loose_wire_goes_unnoticed():
    w = World()
    w.sim.nodes["201/living"].broken["co2"] = "loose"
    w.run(240)
    assert not w.alerts


def test_node_down_is_reported_and_recovers(w):
    w.sim.nodes["201/kitchen"].online = False
    w.run(20)
    assert first(w, "unit:201", "node_down")[0] <= 16 and first(w, "manager", "unit_node")
    w.sim.nodes["201/kitchen"].online = True
    w.run(5)
    assert first(w, "unit:201", "node_up")


def test_whole_flat_down_is_one_message(w):
    for r in ("living", "bedroom", "kitchen", "bathroom"):
        w.sim.nodes[f"201/{r}"].online = False
    w.run(25)
    assert [k for _, who, k in w.alerts if who == "unit:201"] == ["flat_down"]


def test_repaired_sensor_is_used_again(w):
    n = w.sim.nodes["201/living"]
    n.broken["co2"] = "missing"
    w.run(20)
    n.broken.clear()
    w.run(30)
    assert first(w, "unit:201", "sensor_fixed") and "co2" in w.hub.rooms["201/living"].last


def test_a_sensor_that_dies_during_an_alarm_never_cancels_it(w):
    w.play("lpg")
    w.run(30)
    w.sim.nodes["201/kitchen"].broken["lpg"] = "missing"
    w.run(90)
    assert ("201", "lpg") in w.hub.active and w.hub.active["201", "lpg"].sensor_doubt
    assert w.hub.units["201"].locked and w.when("family:201", "help_lpg") is not None


def test_a_real_leak_is_never_called_a_fault(w):
    for scene in ("lpg", "co"):
        w.play(scene)
    w.run(300)
    assert not [a for a in w.alerts if a[2].startswith(("fault_", "unit_fault"))]


def test_unknown_air_is_never_shown_as_good(w, tmp_path, monkeypatch):
    from nivas import config
    from nivas.runtime import Runtime
    monkeypatch.setattr(config, "DATA", tmp_path)
    rt = Runtime()
    rt.hub = w.hub
    for r in ("living", "bedroom"):
        w.sim.nodes[f"201/{r}"].broken.update(co2="missing", t="missing")
    w.run(10)
    v = rt._flat("201", "unit")
    assert v["air"] is None and v["co2"] is None and v["forecast"] is None and v["occupancy"] == "unknown"
    assert v["comfort"]                                       # borrowed from the kitchen's working thermometer
    json.dumps(rt._building())
    asyncio.run(rt.http.aclose())


@pytest.mark.parametrize("lang", ["en", "hi", "kn"])
def test_every_fault_has_advice_in_every_language(w, lang):
    for scene, room, kind in (("unplug", "kitchen", "fault_missing"), ("garbage", "living", "fault_erratic")):
        switch(w.sim, "201", scene, True)
        w.run(20)
        p = story.packet(w.hub, "201", room, kind, language=text.NAMES[lang], device={"kitchen": "gas", "living": "air"}[room])
        r = template(p, kind, lang)
        assert r["explanation"] and "{" not in r["explanation"] and r["actions"] and r["likely_cause"]
        assert p["minimum_severity"] == ("warning" if room == "kitchen" else "advisory")
        for a in w.hub.alerts:
            assert text.say("alert", a["key"], lang, **a["params"])


def test_real_node_learns_its_own_signal_first(w):
    h = w.hub.rooms["101/living"].health
    good = [0.1, 0.5, 3.0, 0.0]
    for _ in range(300):
        w.hub._own(h, "t", good)
    assert isinstance(h.own["t"], health.Signals) and not h.odd["t"]
    w.hub._own(h, "t", [1.5, 2.5, 6.0, 0.0])
    assert h.odd["t"] == 1


def test_two_faults_at_once_are_named_separately(w):
    seen = []
    w.hub.on_trigger = lambda u, r, k, i: seen.append(k)
    w.sim.nodes["201/living"].broken.update(co2="missing", db="missing")
    w.run(8)
    assert sorted(seen) == ["fault_missing:air", "fault_missing:sound"]


def test_a_dht11_that_drops_readings_is_noticed_but_still_usable(w):
    w.sim.nodes["201/bedroom"].broken.update(t="loose", rh="loose")
    w.run(60)
    assert w.hub.devices("201")["bedroom"]["sensors"]["climate"] != "ok"


def test_a_steady_dht11_is_not_called_stuck_until_the_flat_moves_on(w):
    n = w.sim.nodes["201/bathroom"]
    n.broken.update(t="frozen", rh="frozen")
    w.run(300)
    assert not first(w, "unit:201", "fault_frozen")
    w.play("heat")
    w.run(240)
    assert first(w, "unit:201", "fault_frozen")


def test_twin_works_out_the_window_without_a_sensor(w):
    w.play("guests")
    w.run(3000, 5)
    twin = w.hub.rooms["201/living"].twin
    assert twin.window == 0
    w.sim.b.set("201/living", window=1)
    w.run(900, 5)
    assert twin.window == 1
    w.sim.b.set("201/living", window=0)
    w.run(2400, 5)
    assert twin.window == 0
