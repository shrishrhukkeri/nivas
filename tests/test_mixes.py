"""Any mix of Lab scenes must be handled correctly. Six flats run at once, each with its own mix."""
import itertools
import json
import random

import numpy as np
import pytest

from nivas.clock import ManualClock
from nivas.hub import Hub
from nivas.layout import UNITS
from nivas.scenes import SCENES, clear, switch
from nivas.sim.nodes import Simulator

KEYS = list(SCENES)
PAIRS = list(itertools.permutations(KEYS, 2))                  # both orders
BATCHES = [PAIRS[i:i + 6] for i in range(0, len(PAIRS), 6)]


class World:
    def __init__(self):
        self.ck, self.log = ManualClock(), []
        self.hub = Hub(self.ck, lambda t, p: self.sim.command(t, p))
        self.sim = Simulator(self.hub.ingest)
        self.run(60)
        self.log.clear()
        self.hub.on_alert = lambda a: self.log.append((self.ck.wall(), a["params"].get("unit"), a["to"].split(":")[0], a["key"]))
        self.hub.on_trigger = lambda u, r, k, i: self.log.append((self.ck.wall(), u, "trigger", k))

    def run(self, seconds):
        for _ in range(int(seconds)):
            self.ck.advance(1), self.sim.advance(1), self.sim.poll(self.ck.sim(), True), self.hub.tick()

    def first(self, unit, to, start, since=0.0):
        return next((t for t, u, who, k in self.log if u == unit and who == to and k.startswith(start) and t >= since), None)


def expect(w, unit, on, blind, since):
    """What must be true after the scenes in `on` have run for 100 s. `blind`: the gas sensor was gone before the leak."""
    h, saw = w.hub, lambda to, k: w.first(unit, to, k, since)
    leak = "lpg" in on and not blind
    assert (saw("unit", "lpg_critical") is not None) == leak
    assert h.units[unit].locked == leak
    assert (saw("unit", "co_critical") is not None) == ("co" in on)
    for gas, real in (("lpg", leak), ("co", "co" in on)):
        if real:
            alarm, family, manager = saw("unit", f"{gas}_critical"), saw("family", f"help_{gas}"), saw("manager", f"help_{gas}")
            assert alarm - since < 35 and family == manager is not None
            assert (28 if "crash" in on else 59) <= family - alarm <= 62          # sooner only after a loud crash
        else:
            assert saw("family", f"help_{gas}") is None
    assert (saw("unit", "noise_") is not None) == ("crash" in on)
    status = h.risk(unit)[1]
    if leak or "co" in on:
        assert status == "critical" and h.incidents(unit)[0].hazard != "noise"    # the gas alarm is always on top
        # Once a gas alarm is open, no comfort tips
        start = min(t for t in (saw("unit", "lpg_critical"), saw("unit", "co_critical")) if t)
        assert not [k for t, u, who, k in w.log if u == unit and who == "trigger" and t > start and k in ("stuffy", "humid_heat", "unusual")]
    elif on & {"offline", "unplug", "garbage", "crash"}:
        assert status != "good"
    if "unplug" in on:                                                             # a blind spot is always reported, never shown as safe
        assert saw("unit", "fault_missing") is not None and saw("manager", "unit_fault") is not None
        assert h.devices(unit)["kitchen"]["sensors"]["gas"] == "missing"
    if "offline" in on:
        assert saw("unit", "node_down") is not None and not h.can_switch(unit) and h.comfort_known(unit)
    elif "garbage" in on:
        assert saw("unit", "fault_erratic") is not None and "co2" not in h.rooms[f"{unit}/living"].last
    if not on & {"offline", "unplug", "garbage", "loose"}:
        assert not [k for _, u, who, k in w.log if u == unit and who == "manager" and k in ("unit_fault", "unit_node", "unit_flat")]


def back_to_normal(w, unit):
    assert not w.hub.incidents(unit) and not w.hub.units[unit].locked, unit
    d = w.hub.devices(unit)
    assert all(n["node"] == "ok" and set(n["sensors"].values()) == {"ok"} for n in d.values()), d
    assert w.hub.risk(unit)[1] in ("good", "stuffy")
    rooms = [w.sim.index(unit, r) for r in ("living", "bedroom", "kitchen", "bathroom")]
    for k, v in w.sim.b.u.items():
        if k in ("fan", "ac"):                 # may be off now to save power, but never left running by a scene
            assert (v[rooms] <= w.sim.base[k][rooms]).all(), k
        else:
            assert np.allclose(v[rooms], w.sim.base[k][rooms]), k
    assert not any(w.sim.nodes[f"{unit}/{r}"].locked or w.sim.nodes[f"{unit}/{r}"].broken for r in d)


def finish(w, unit):
    w.hub.im_ok(unit)                 # a crash is over only when someone answers
    clear(w.sim, unit)


@pytest.mark.parametrize("n", range(len(BATCHES)))
def test_every_pair_in_both_orders(n):
    w = World()
    since = w.ck.wall()
    batch = dict(zip(UNITS, BATCHES[n]))
    for unit, (first, _) in batch.items():
        switch(w.sim, unit, first, True)
    w.run(5)
    for unit, (_, second) in batch.items():
        switch(w.sim, unit, second, True)
    w.run(100)
    for unit, pair in batch.items():
        try:
            expect(w, unit, set(pair), set(pair) == {"unplug", "lpg"}, since)   # 5 s is too soon for the leak to have been found
        except AssertionError as e:
            raise AssertionError(f"{unit} {pair}: {e} {[(round(t - since), who, k) for t, u, who, k in w.log if u == unit]}") from e
    for unit in batch:
        finish(w, unit)
    w.run(150)
    for unit, pair in batch.items():
        try:
            back_to_normal(w, unit)
        except AssertionError as e:
            raise AssertionError(f"after {unit} {pair}: {e}") from e


@pytest.mark.parametrize("seed", range(5))
def test_random_mixes_flipped_at_random_times(seed):
    rng, w = random.Random(seed), World()
    since = w.ck.wall()
    mixes = {u: rng.sample(KEYS, rng.randint(3, len(KEYS))) for u in UNITS}
    for step in range(4):                                                # in any order, a few seconds apart
        for u, mix in mixes.items():
            for k in mix[step::4]:
                switch(w.sim, u, k, True)
        w.run(rng.randint(1, 4))
    w.run(105)
    for u, mix in mixes.items():
        gone = "unplug" in mix and "lpg" in mix and (mix.index("unplug") % 4 <= mix.index("lpg") % 4 or w.first(u, "unit", "lpg_critical") is None)
        try:
            expect(w, u, set(mix), gone, since)
        except AssertionError as e:
            raise AssertionError(f"{u} {mix}: {e} {[(round(t - since), who, k) for t, uu, who, k in w.log if uu == u]}") from e
    for _ in range(12):                                                  # now flip things at random, quickly
        for u in UNITS:
            k = rng.choice(KEYS)
            switch(w.sim, u, k, k not in w.sim.scenes[u])
        w.run(rng.randint(0, 9))
    for u in UNITS:
        finish(w, u)
    w.run(150)
    for u in UNITS:
        back_to_normal(w, u)


def test_a_leak_found_before_the_sensor_goes_keeps_its_alarm():
    w = World()
    switch(w.sim, "201", "lpg", True)
    w.run(30)
    assert w.hub.units["201"].locked
    switch(w.sim, "201", "unplug", True)
    w.run(20)
    inc = w.hub.incidents("201")[0]
    assert inc.sensor_doubt and w.hub.units["201"].locked
    switch(w.sim, "201", "lpg", False)
    w.run(200)
    assert w.hub.units["201"].locked and inc.stage == "escalated"        # nothing can prove it is safe yet
    switch(w.sim, "201", "unplug", False)
    w.run(40)                                                            # clean air for 30 s, then it lets go
    assert not w.hub.units["201"].locked and not w.hub.incidents("201")


def test_plugging_the_sensor_back_finds_the_leak_at_once():
    w = World()
    switch(w.sim, "302", "unplug", True), switch(w.sim, "302", "lpg", True)
    w.run(60)
    assert not w.hub.incidents("302") and w.hub.risk("302")[1] == "fault"
    switch(w.sim, "302", "unplug", False)
    w.run(5)
    assert w.hub.incidents("302")[0].hazard == "lpg"


def test_a_node_that_restarts_during_a_leak_is_locked_again():
    w = World()
    switch(w.sim, "201", "lpg", True)
    w.run(30)
    node = w.sim.nodes["201/living"]
    node.locked, node.seq = False, 0                                     # power blip: the relay forgets
    w.run(2)
    assert node.locked
    switch(w.sim, "201", "offline", True)
    w.run(20)
    node.locked = False
    switch(w.sim, "201", "offline", False)
    w.run(2)
    assert node.locked


def test_ok_after_an_unanswered_crash_tells_the_family():
    w = World()
    switch(w.sim, "101", "crash", True)
    w.run(65)
    assert w.first("101", "family", "help_noise")
    w.hub.im_ok("101")
    assert w.first("101", "family", "said_ok")


def test_questions_during_a_gas_alarm_get_safety_steps():
    from nivas.ai import story
    from nivas.ai.copilot import template
    w = World()
    switch(w.sim, "201", "heat", True), switch(w.sim, "201", "lpg", True)
    w.run(35)
    p = story.packet(w.hub, "201", "living", "question", None, "Can I turn on the AC?")
    assert [a["id"] for a in p["actions"]][0] == "no_switches" and p["minimum_severity"] == "critical" and p["live_alarm"]["what"] == "cooking gas leak"
    assert template(p, "question", "en")["explanation"] == template(story.packet(w.hub, "201", "kitchen", "lpg_critical", w.hub.incidents("201")[0]), "lpg_critical", "en")["explanation"]
    switch(w.sim, "201", "co", True)
    w.run(35)
    co = next(i for i in w.hub.incidents("201") if i.hazard == "co")
    ids = [a["id"] for a in story.actions(w.hub, "201", "bathroom", "co_critical")]
    assert ids[0] == "no_switches" and "appliance_off" not in ids and co.stage in ("alert", "escalated")
    json.dumps(p)


def test_a_model_can_never_drop_the_first_safety_step_or_answer_over_an_alarm():
    import asyncio
    from nivas.ai.copilot import Copilot
    w, asked = World(), []

    class Model:
        async def ready(self):
            return True

        async def ask(self, system, prompt, schema, **k):
            asked.append(prompt)
            return json.dumps({"severity": "critical", "explanation": "Gas is leaking in the kitchen.", "likely_cause": "A loose hose.", "actions": ["open_windows"], "emergency_summary": "Gas leak in the kitchen.", "confidence": 0.9})
    c = Copilot(w.hub, None, Model(), lambda card: None)
    c.private.add("201")

    class Cloud:
        configured, up = True, False

        async def ask(self, system, prompt, schema, **k):
            from nivas.ai.llm import LLMError
            if not self.up:
                raise LLMError("offline")
            return await Model().ask(system, prompt, schema), "cloud"
    c.groq = Cloud()
    switch(w.sim, "201", "lpg", True)
    w.run(30)

    async def main():
        q = await c.handle("201", "living", "question", None, "Can I turn on the AC?")
        assert q["reply"]["actions"][0] == "no_switches" and q["source"] == "rules" and not asked
        a = await c.handle("201", "kitchen", "lpg_critical", w.hub.incidents("201")[0])
        assert a["source"] == "rules" and not asked          # offline, an alarm keeps its checked text: a small model never rewords it
        c.groq.up = True
        a = await c.handle("201", "kitchen", "lpg_critical", w.hub.incidents("201")[0])
        assert asked and a["source"] == "groq" and a["reply"]["actions"] == ["no_switches", "open_windows"]
    asyncio.run(main())


def test_ai_may_only_call_help_early_for_a_reason_the_sensors_show():
    w = World()
    switch(w.sim, "201", "lpg", True)
    w.run(12)
    inc = w.hub.incidents("201")[0]
    assert inc.stage == "alert" and not w.hub.may_hurry(inc), "just past the limit: the resident gets the full minute"
    inc.value = 3200
    assert w.hub.may_hurry(inc)
    inc.value, inc.node_lost = 2100, True
    assert w.hub.may_hurry(inc)


def test_the_most_urgent_reply_goes_first():
    import asyncio
    from nivas.ai.copilot import Turns

    async def main():
        t, order = Turns(), []

        async def job(name, urgency):
            await t.take(urgency)
            order.append(name)
            await asyncio.sleep(0.001)
            t.give()
        await asyncio.gather(*(job(n, u) for n, u in (("first", 3), ("loose wire", 3), ("question", 2), ("gas", 0), ("noise", 1))))
        assert order == ["first", "gas", "noise", "question", "loose wire"] and not t.busy
    asyncio.run(main())
