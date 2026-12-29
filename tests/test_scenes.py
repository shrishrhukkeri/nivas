"""Every Lab scene must do what its card says. Runs the real hub and virtual nodes on a manual clock."""
import pytest

from nivas.clock import ManualClock
from nivas.hub import Hub
from nivas.scenes import clear, switch
from nivas.sim.nodes import Simulator


class World:
    def __init__(self):
        self.ck, self.alerts, self.triggers = ManualClock(), [], []
        self.hub = Hub(self.ck, lambda t, p: self.sim.command(t, p))
        self.sim = Simulator(self.hub.ingest)
        self.hub.on_alert = lambda a: self.alerts.append((self.t, a["to"], a["key"]))
        self.hub.on_trigger = lambda u, r, k, i: self.triggers.append((self.t, u, k))
        self.start = self.ck.wall()
        self.run(60)
        self.start = self.ck.wall()
        self.alerts.clear(), self.triggers.clear()

    @property
    def t(self):
        return self.ck.wall() - self.start

    def run(self, seconds, step=0.25):
        for k in range(int(seconds / step)):
            self.ck.advance(step), self.sim.advance(step)
            self.sim.poll(self.ck.sim(), step >= 1 or k % 4 == 0)
            self.hub.tick()

    def play(self, scene, unit="201"):
        assert switch(self.sim, unit, scene, True)

    def when(self, to, start):
        return next((t for t, who, key in self.alerts if who == to and key.startswith(start)), None)


@pytest.fixture
def w():
    return World()


def test_co_calls_family_and_security_60_s_after_the_alarm(w):
    w.play("co")
    w.run(110)
    alarm, family, manager = w.when("unit:201", "co_critical"), w.when("family:201", "help_co"), w.when("manager", "help_co")
    assert alarm is not None and alarm < 30
    assert family == manager and 59 <= family - alarm <= 62


def test_lpg_locks_switches_until_the_air_is_safe(w):
    w.play("lpg")
    w.run(40)
    assert w.when("unit:201", "lpg_critical") < 30
    assert w.hub.units["201"].locked
    clear(w.sim, "201")
    w.run(60)
    assert not w.hub.units["201"].locked and ("201", "lpg") not in w.hub.active


def test_im_ok_pauses_help_then_asks_again_while_still_dangerous(w):
    w.play("lpg")
    w.run(40)
    assert w.hub.im_ok("201")
    w.run(40)
    assert w.when("family:201", "help_") is None
    w.run(30)
    assert w.when("unit:201", "ask_again") is not None


def test_cooking_raises_no_alarm(w):
    w.play("cooking")
    w.run(1800, 1)
    assert not [a for a in w.alerts if a[2].startswith(("co_", "lpg_", "help_"))]


def test_guests_make_the_room_stuffy_and_count_as_a_group(w):
    w.play("guests")
    w.run(3600, 5)
    assert any(u == "201" and k == "stuffy" for _, u, k in w.triggers)
    assert w.hub.occupancy("201") == "3+"


def test_opening_the_window_clears_the_air(w):
    w.play("guests")
    w.run(3600, 5)
    before = w.hub.rooms["201/living"].last["co2"]
    w.sim.b.set("201/living", window=1)
    w.run(1800, 5)
    assert w.hub.rooms["201/living"].last["co2"] < before * 0.75


def test_humid_heat_is_noticed(w):
    w.play("heat")
    w.run(900, 1)
    assert any(u == "201" and k == "humid_heat" for _, u, k in w.triggers)


def test_crash_asks_if_you_are_ok(w):
    w.play("crash")
    w.run(5)
    assert w.when("unit:201", "noise_") is not None


def test_offline_node_is_noticed(w):
    w.play("offline")
    w.run(30)
    assert not w.hub.online(w.hub.rooms["201/living"])
    assert w.hub.risk("201")[1] == "offline"
