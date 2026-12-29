"""Automatic comfort: it acts on what the sensors say, tells the resident, and always gives way."""
import json

import pytest

from nivas import config
from nivas.scenes import SCENES
from test_runtime import lab


@pytest.fixture(autouse=True)
def own_data(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA", tmp_path)


def flat():
    rt, run = lab()
    rt.auto.reset(rt.hub)
    told = []
    rt.hub.on_alert = lambda a: told.append(a["key"]) if a["to"] == "unit:101" else None

    def go(seconds):
        for _ in range(seconds):
            run(1)
            while not rt.out.empty():              # orders on their way to the node
                rt.sim.command(*rt.out.get_nowait())
            rt.auto.tick()
    return rt, go, told


def now(rt, unit="101"):
    return rt.auto.settings(unit)


def test_a_hot_afternoon_turns_the_ac_on_and_switching_it_off_saves_power():
    rt, go, told = flat()
    rt.scene("101", "heat", True)
    assert now(rt) == {"fan": 1, "ac": 1, "set": 24} and told == ["auto_heat_ac"], "at once, and never warmer than they had it"
    go(25)
    assert now(rt) == {"fan": 1, "ac": 1, "set": 24}
    i = rt.sim.index("101", "living")
    assert rt.sim.b.u["ac"][i] == 1, "the order must reach the node"
    rt.scene("101", "heat", False)
    assert now(rt) == {"fan": 0, "ac": 0, "set": 24} and told[-1] == "auto_save" and rt.auto.view("101")["saved"], "in the same moment"
    go(40)
    assert rt.sim.b.u["fan"][i] == rt.sim.b.u["ac"][i] == 0 and told.count("auto_save") == 1 and not rt.auto.view("101")["saved"]


def test_more_guests_turn_the_fan_on_and_the_ac_down():
    rt, go, told = flat()
    before = now(rt)
    rt.scene("101", "guests", True)
    assert now(rt) == {"fan": 1, "ac": 1, "set": before["set"] - 2}, "at once"
    go(3000)
    assert now(rt) == {"fan": 1, "ac": 1, "set": before["set"] - 2} and told.count("auto_crowd_ac") == 1, "and for as long as they stay"
    rt.scene("101", "guests", False)
    go(5)
    assert not now(rt)["ac"] and not now(rt)["fan"] and rt.auto.view("101")["saved"]


def test_a_real_room_is_judged_by_its_sensors_alone():
    """No Lab switch here: people and heat arrive, and only the readings say so."""
    rt, go, told = flat()
    before = now(rt)
    rt.sim.b.set("101/living", people=6, met=1.3, window=0)
    go(100)
    assert now(rt) == {"fan": 1, "ac": 1, "set": before["set"] - 2} and told.count("auto_crowd_ac") == 1
    rt, go, told = flat()
    rt.sim.b.set("201/living", ac=0, people=2)
    rt.hub.units["201"].ac["on"] = 0
    i = rt.sim.index("201", "living")
    for _ in range(25):
        rt.sim.b.t[i] = rt.sim.b.tm[i] = 32.5
        go(1)
    assert now(rt, "201")["ac"] == 1


def test_both_at_once_and_ending_one_keeps_the_other():
    rt, go, told = flat()
    rt.scene("101", "heat", True), rt.scene("101", "guests", True)
    go(110)
    assert now(rt)["set"] == 22 and {"auto_heat_ac", "auto_crowd_ac"} <= set(told)
    rt.scene("101", "guests", False)
    go(3)
    assert now(rt) == {"fan": 1, "ac": 1, "set": 24} and rt.auto.view("101")["why"] == ["heat"]


def test_an_ac_that_was_off_is_started_and_goes_off_again():
    for key, setpoint in (("heat", 26), ("guests", 24)):
        rt, go, _ = flat()
        before = now(rt, "202")
        assert before["ac"] == 0
        rt.scene("202", key, True)
        assert now(rt, "202") == {"fan": 1, "ac": 1, "set": setpoint}, key
        go(900)
        assert now(rt, "202") == {"fan": 1, "ac": 1, "set": setpoint}, key
        rt.scene("202", key, False)
        go(3)
        assert not now(rt, "202")["ac"] and not now(rt, "202")["fan"] and rt.auto.view("202")["why"] == []


def test_all_off_during_a_gas_alarm_saves_power_once_the_switches_unlock():
    rt, go, told = flat()
    rt.scene("101", "heat", True), rt.scene("101", "lpg", True)
    go(40)
    assert rt.hub.units["101"].locked
    rt.scene("101", "heat", False)
    assert now(rt)["ac"] == 1 and "auto_save" not in told, "locked: not even NIVAS touches a switch"
    rt.clear_scenes("101")
    go(3)
    assert not now(rt)["ac"] and not now(rt)["fan"] and told.count("auto_save") == 1


def test_an_empty_room_saves_power_and_a_choice_the_resident_made_stays():
    rt, go, told = flat()
    i = rt.sim.index("101", "living")
    for _ in range(25):
        rt.sim.b.t[i] = rt.sim.b.tm[i] = 32.5
        go(1)
    assert now(rt)["ac"] == 1 and rt.auto.view("101")["why"] == ["heat"]
    rt.sim.b.set("101/living", people=0)
    go(910)
    assert not now(rt)["ac"] and told[-1] == "auto_save" and "auto_back" not in told
    rt, go, told = flat()
    rt.scene("101", "heat", True)
    assert rt.control("101", {"ac": True, "set": 23, "fan": False})
    rt.scene("101", "heat", False)
    go(5)
    assert now(rt) == {"fan": 0, "ac": 1, "set": 23} and "auto_save" not in told


def test_the_resident_always_wins():
    rt, go, _ = flat()
    rt.scene("101", "heat", True)
    go(25)
    assert rt.control("101", {"ac": False, "fan": False})
    go(300)
    assert now(rt)["ac"] == 0 and now(rt)["fan"] == 0 and rt.auto.view("101")["paused"]
    rt.auto.enable("201", False)
    rt.scene("201", "guests", True)
    go(120)
    assert rt.auto.view("201")["why"] == []


def test_nothing_is_switched_during_a_gas_alarm_and_it_carries_on_afterwards():
    rt, go, _ = flat()
    rt.scene("101", "lpg", True)
    go(40)
    assert rt.hub.units["101"].locked
    held, i = now(rt), rt.sim.index("101", "living")
    relay = rt.sim.b.u["fan"][i], rt.sim.b.u["ac"][i]
    rt.scene("101", "heat", True)
    go(60)
    assert now(rt) == held and (rt.sim.b.u["fan"][i], rt.sim.b.u["ac"][i]) == relay and rt.auto.view("101")["blocked"] == "locked"
    rt.scene("101", "lpg", False)
    go(20)
    assert now(rt)["fan"] == 1 and now(rt)["ac"] == 1


def test_an_ordinary_evening_is_left_alone():
    rt, go, told = flat()
    before = {u: now(rt, u) for u in rt.hub.units}
    go(900)
    assert {u: now(rt, u) for u in rt.hub.units} == before and not [k for k in told if k.startswith("auto")]


def test_ordinary_cooking_says_nothing_at_all():
    rt, go, told = flat()
    rt.scene("101", "cooking", True)
    go(300)
    assert not rt.hub.active and not [k for k in told if "lpg" in k or "co_" in k]


# ---- a real node joins ---------------------------------------------------------------------------------
def real(rt, room, seq, **r):
    rt._ingest(f"nivas/101/{room}/telemetry", json.dumps(r | {"seq": seq, "hw": 1, "lv": {}}, separators=(",", ":")).encode())


def test_a_real_node_takes_its_room_over_and_the_dummy_bedroom_follows_it():
    rt, go, _ = flat()
    for key in ("guests", "co"):
        rt.scene("101", key, True)
    go(40)
    assert rt.hub.active
    for s in range(1, 1201):
        real(rt, "living", s, t=20, rh=50, co2=600 + s % 7, pir=1, db=41.0 + s % 3)
        go(1)
    assert rt.playing("101") == ["co"], "scenes in the real room stop; the simulated bathroom carries on"
    v = rt._flat("101", "unit")
    assert v["rooms"]["living"]["real"] and v["rooms"]["living"]["t"] == 20 and not v["rooms"]["bedroom"]["real"]
    assert abs(v["rooms"]["bedroom"]["t"] - 20) < 5 and v["rooms"]["bedroom"]["co2"] < 900
    assert all(x == "ok" for x in v["devices"]["bedroom"]["sensors"].values())
    assert {"guests", "heat", "crash", "offline", "garbage", "loose"} == set(rt.lab()["live"]["101"]) and not rt.lab()["live"]["102"]


def test_every_buzzer_in_the_flat_joins_an_alarm_and_stops_with_it():
    rt, go, _ = flat()
    sent, pub = [], rt.hub.publish
    rt.hub.publish = lambda t, p: (sent.append((t, json.loads(p))), pub(t, p))
    rt.scene("101", "co", True)
    go(70)
    buzz = [(t, p["buzz"]) for t, p in sent if "buzz" in p]
    assert ("nivas/101/living/cmd", 2) in buzz and buzz.count(("nivas/101/living/cmd", 2)) >= 3, "repeated while it lasts"
    rt.scene("101", "co", False)
    assert [p["buzz"] for t, p in sent if "buzz" in p][-1] == 0


def test_scene_names_match_their_nodes():
    from nivas.scenes import NEEDS
    assert set(NEEDS) == set(SCENES)


def test_the_copilot_explains_the_heat_right_after_nivas_steps_in():
    rt, go, told = flat()
    seen = []
    rt.copilot.handle = lambda unit, room, kind, inc=None, *a: seen.append((unit, kind)) or _nothing()
    rt.spawn, rt.hub.on_trigger = lambda c: c.close(), rt._trigger
    rt.scene("101", "heat", True)
    go(25)
    assert seen == [("101", "humid_heat")] and told == ["auto_heat_ac"], "one explanation, and no second alert for the same thing"
    from nivas.ai import answers
    text, _ = answers.answer(rt.hub, "101", "living", "hot", [])
    assert "feels hot" in text and "AC and fan are now cooling" in text


async def _nothing():
    return None


def seen(rt, unit="101"):
    return rt.view(f"unit:{unit}")["guests"]


@pytest.mark.parametrize("unit", ["101", "102", "302"])
def test_guests_are_drawn_at_once_and_leave_at_once(unit):
    rt, go, _ = flat()
    go(5)
    assert not seen(rt, unit)
    rt.scene(unit, "guests", True)
    assert seen(rt, unit), "in the same moment as the message about more people"
    go(900)
    assert seen(rt, unit), "and for as long as they stay"
    rt.scene(unit, "guests", False)
    assert not seen(rt, unit)
    go(300)
    assert not seen(rt, unit)


def test_guests_stay_in_the_picture_whoever_controls_the_fan():
    rt, go, _ = flat()
    rt.auto.enable("102", False)
    rt.scene("102", "guests", True)
    assert seen(rt, "102"), "automatic comfort is off, but they are still there"
    rt.scene("101", "guests", True)
    rt.auto.manual("101")
    go(30)
    assert seen(rt), "using a switch does not send them home"


def test_a_group_is_also_noticed_from_the_sensors_alone():
    rt, go, _ = flat()
    go(200)
    assert not seen(rt)
    rt.sim.b.set("101/living", people=6)
    go(300)
    assert seen(rt)
