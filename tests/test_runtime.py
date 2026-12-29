"""The demo building starts with a calm hour behind it, and alarm scenes always have a working sensor."""
import asyncio
import json
import time

import pytest

from nivas import config
from nivas.layout import ROOMS
from nivas.runtime import Runtime
from nivas.scenes import SCENES, switch
from test_scenes import World


@pytest.fixture(autouse=True)
def own_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)


def test_demo_starts_with_history_and_no_alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)
    rt = Runtime()
    t = time.time()
    rt._warm()
    assert time.time() - t < 5
    v = rt._flat("101", "unit")
    pts = rt.series("101", "living", "co2", 60)["points"]
    assert len(pts) > 60 and abs(pts[-1][0] - time.time()) < 30
    assert v["ready"] and v["air"] is not None and not rt.hub.alerts and not rt.hub.active
    assert all(s == "ok" for d in v["devices"].values() for s in d["sensors"].values())
    asyncio.run(rt.http.aclose())


def test_a_removed_sensor_stays_out_until_it_is_switched_back():
    w = World()
    switch(w.sim, "201", "unplug", True)
    w.run(10)
    w.play("lpg")
    w.run(40)
    assert ("201", "lpg") not in w.hub.active and w.hub.risk("201")[1] == "fault"      # reported as a blind spot, never as safe
    switch(w.sim, "201", "unplug", False)
    w.run(10)
    assert ("201", "lpg") in w.hub.active


def lab():
    """A Runtime driven by hand: its simulated readings reach the hub late, as they do over MQTT."""
    from collections import deque as queue

    from nivas.clock import ManualClock
    rt = Runtime()
    ck, way = ManualClock(), queue()
    rt.clock = rt.hub.clock = ck
    rt.sim._publish = lambda t, p: way.append((t, p))
    for n in rt.sim.nodes.values():
        n.publish = rt.sim._publish
    rt.hub.publish = lambda t, p: rt.sim.command(t, p)
    rt.hub.on_alert, rt.hub.on_trigger = lambda a: None, lambda *a: None       # no phones or AI in this test

    def run(seconds):
        for _ in range(int(seconds)):
            while len(way) > 27:                       # the newest second of readings is always still on its way
                rt.hub.ingest(*way.popleft())
            ck.advance(1), rt.sim.advance(1), rt.sim.poll(ck.sim(), True), rt.hub.tick()
    run(60)
    return rt, run


def calm(rt, unit):
    h, d = rt.hub, rt.hub.devices(unit)
    assert not h.incidents() and not h.units[unit].locked and not rt.playing(unit), h.incidents()
    assert all(n["node"] == "ok" and set(n["sensors"].values()) == {"ok"} for n in d.values()), d
    assert h.risk(unit)[1] in ("good", "stuffy")


@pytest.mark.parametrize("mix", [["lpg"], ["co"], ["lpg", "co", "guests", "heat", "cooking"], ["unplug"], ["garbage"], ["offline"], ["crash"], list(SCENES)])
def test_switching_off_in_the_lab_ends_everything_at_once_and_it_stays_ended(mix):
    rt, run = lab()
    rooms, b = [rt.sim.index("201", r) for r in ROOMS], rt.sim.b
    before = {f: getattr(b, f)[rooms].copy() for f in ("t", "w", "co2")}
    for k in mix:
        rt.scene("201", k, True)
    run(75)
    assert rt.hub.incidents("201") or any(n["node"] != "ok" or set(n["sensors"].values()) != {"ok"} for n in rt.hub.devices("201").values())
    rt.clear_scenes("201")
    assert b.lpg[rooms].max() < 1 and b.co[rooms].max() < 1      # ordinary air holds about 0.5 ppm CO
    if set(mix) & {"guests", "heat", "cooking", "co"}:
        assert all((getattr(b, f)[rooms] == v).all() for f, v in before.items())
    calm(rt, "201")                                           # the same moment, with old readings still on their way
    sent = len(rt.hub.alerts)
    for _ in range(12):
        run(5)
        calm(rt, "201")
    assert not [a for a in list(rt.hub.alerts)[:len(rt.hub.alerts) - sent] if a["level"] != "info"]
    assert not rt.sim.nodes["201/living"].locked
    asyncio.run(rt.http.aclose())


@pytest.mark.parametrize("key,room,device,problem", [("offline", "living", None, "offline"), ("unplug", "kitchen", "gas", "missing"), ("garbage", "living", "air", "erratic"), ("loose", "living", "air", "suspect")])
def test_a_fault_switched_on_in_the_lab_is_noticed_in_the_same_moment_and_only_once(key, room, device, problem):
    from nivas import health
    rt, run = lab()
    rt.hub.signals = health.train(200)
    seen = []
    rt.hub.on_trigger = lambda u, r, k, i: seen.append((u, r, k))
    for u in ("201", "302"):
        seen.clear()
        t = time.perf_counter()
        rt.scene(u, key, True)
        assert time.perf_counter() - t < 1
        want = [(u, room, "node_down" if device is None else f"fault_{problem}:{device}")]
        d = rt.hub.devices(u)[room]
        assert seen == want and (d["node"] if device is None else d["sensors"][device]) == problem
        run(40)
        assert seen == want, "old readings still on their way must not flip it back"
        rt.scene(u, key, False)
        calm(rt, u)
    asyncio.run(rt.http.aclose())


def test_ending_one_scene_leaves_the_others_alone_and_it_can_start_again():
    rt, run = lab()
    for k in ("lpg", "co", "unplug", "offline"):
        rt.scene("201", k, True)
        run(12)
    rt.scene("201", "co", False)
    run(5)
    assert [i.hazard for i in rt.hub.incidents("201")] == ["lpg"] and rt.hub.units["201"].locked
    rt.scene("201", "offline", False)
    run(3)
    assert rt.sim.nodes["201/living"].locked                    # back in the middle of a leak, so it is locked again
    rt.scene("201", "unplug", False)
    run(5)
    assert not rt.hub.incidents("201")[0].sensor_doubt
    rt.scene("201", "lpg", False)
    calm(rt, "201")
    rt.scene("201", "lpg", True)
    run(30)
    assert rt.hub.incidents("201")[0].hazard == "lpg"
    asyncio.run(rt.http.aclose())


def test_the_lab_can_never_cut_short_a_real_alarm():
    rt, run = lab()
    rt.sim.skip.add("201/kitchen")
    msg = lambda n: json.dumps({"lpg": 2600, "t": 28, "rh": 60, "seq": n, "hw": 1, "lv": {"lpg": "critical"}}).encode()
    rt.scene("201", "lpg", True)
    for n in range(5):
        rt.hub.ingest("nivas/201/kitchen/telemetry", msg(n))
        run(1)
    rt.clear_scenes("201")
    assert rt.hub.incidents("201")[0].hazard == "lpg" and rt.hub.units["201"].locked
    asyncio.run(rt.http.aclose())
