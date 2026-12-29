"""Automatic comfort. When it gets hot or many people arrive, NIVAS sets the fan and AC by itself.

It decides from sensors only and says what it did and why. When it is over it puts the resident's own
settings back, or switches the fan and AC off to save power if the room is empty or the Lab ended it. A resident's switch always wins: it then stays out of the way for half an hour.
During a gas or CO alarm it touches nothing.
"""
from collections import deque

import numpy as np

from . import comfort
from .layout import UNITS

HOT, HOT_S = 0.6, 10.0                 # comfort vote, held for this long
CLIMB = 0.4                            # ppm per second in the living room: about four people or more
LOUD_ROOM = 54.0                       # dB. Voices back up a CO2 rise, so it can be believed sooner
SOON_N, SURE_N = 45, 90                # readings needed with and without voices
EASE_S, EMPTY_S, PAUSE_S = 600.0, 900.0, 1800.0
COOL_SET, COOLEST, WARM = 26, 22, 26   # start at the efficient end of comfortable
SAVED_S = 30.0                         # how long the screens say that power is being saved


class Flat:
    def __init__(self) -> None:
        self.why: dict[str, float] = {}       # "heat" or "crowd" -> since when
        self.kept: set[str] = set()           # reasons the Lab holds on for as long as its switch is on
        self.base: dict | None = None         # the resident's own settings, to go back to
        self.restore = self.cooled = self.saving = False      # saving: switch off at the end, instead of going back
        self.saved = -SAVED_S                 # when it last did
        self.paused = 0.0
        self.guests: float | None = None      # when a group was last noticed, whoever controls the fan and AC
        self.air: deque = deque(maxlen=SURE_N)
        self.seq = None
        self.since: dict[str, float] = {}


class Autopilot:
    def __init__(self, hub, switch) -> None:
        self.hub, self.switch = hub, switch
        self.off: set[str] = set()
        self.reset(hub)

    def reset(self, hub) -> None:
        self.hub = hub
        self.flats = {u: Flat() for u in UNITS}

    # ---- the resident and the Lab ------------------------------------------
    def settings(self, uid: str) -> dict:
        u = self.hub.units[uid]
        return {"fan": u.fan, "ac": u.ac["on"], "set": u.ac["set"]}

    def manual(self, uid: str) -> None:
        """Someone used a switch. Their choice stands."""
        f = self.flats[uid]
        f.why.clear(), f.kept.clear(), f.since.clear(), f.air.clear()
        f.base, f.restore, f.cooled, f.saving, f.saved, f.paused = None, False, False, False, -SAVED_S, self.hub.clock.sim() + PAUSE_S

    def enable(self, uid: str, on: bool) -> None:
        if on:
            self.off.discard(uid)
            self.flats[uid].paused = 0.0
        else:
            self.off.add(uid)
            for why in list(self.flats[uid].why):
                self.release(uid, why)

    def start(self, uid: str, why: str) -> None:
        """The Lab switched a situation on in a simulated flat, so act now. Real rooms wait for their sensors."""
        f = self.flats[uid]
        if uid in self.off:
            return
        f.paused, f.restore, f.saving, f.saved = 0.0, False, False, -SAVED_S
        f.kept.add(why)
        f.why[why] = self.hub.clock.sim()
        if why == "heat":
            self.hub.easing.add(uid)
        self._apply(uid, why)

    def guests(self, uid: str, here: bool) -> None:
        """The Lab brought guests in, or sent them home. Until it does, they stay."""
        self.flats[uid].guests = float("inf") if here else None

    def release(self, uid: str, why: str, save: bool = False) -> None:
        """This reason is over, so undo its part. `save`: nobody needs cooling any more, so end with everything off."""
        f = self.flats[uid]
        f.kept.discard(why)
        f.why.pop(why, None), f.since.clear(), f.air.clear()
        if save and not f.kept:
            f.why.clear()                     # what it noticed by itself came from the same test; if it is still hot it will notice again
        if f.why:
            self._apply(uid)
        elif f.base:
            f.restore, f.saving = True, save
            if save:
                f.base = f.base | {"fan": 0, "ac": 0}
            self._apply(uid)

    # ---- once a second -----------------------------------------------------
    def tick(self) -> None:
        now = self.hub.clock.sim()
        self.hub.easing = {u for u, f in self.flats.items() if "heat" in f.why and now - f.why["heat"] < 1200}
        for uid, f in self.flats.items():
            self._listen(uid, f, now)
            self._count(uid, f, now)
            if f.restore:
                self._apply(uid)
            if uid in self.off or now < f.paused:
                continue
            for why, starts, ends in (("heat", self._hot(uid), self._empty(uid)), ("crowd", self._crowd(uid, f), "crowd" in f.why and not self._crowd(uid, f, 0.5) and self.hub.occupancy(uid) != "3+")):
                if why not in f.why:
                    if self._held(f, why, starts, now, HOT_S if why == "heat" else 0):
                        f.since.pop(f"no {why}", None)
                        f.why[why] = now
                        self._apply(uid, why)
                elif self._held(f, f"no {why}", ends and why not in f.kept, now, EMPTY_S if why == "heat" else EASE_S):
                    empty = self._empty(uid)
                    self.release(uid, why, save=empty)
                    if not empty:
                        self._say(uid, "auto_back", {})
            if f.why:
                self._apply(uid)              # carry on once a gas alarm lets go of the switches

    @staticmethod
    def _held(f: Flat, key: str, true: bool, now: float, seconds: float) -> bool:
        if not true:
            f.since.pop(key, None)
            return False
        return now - f.since.setdefault(key, now) >= seconds

    def _listen(self, uid: str, f: Flat, now: float) -> None:
        room = self.hub.rooms[f"{uid}/living"]
        r = self.hub.fresh(room)
        if "co2" not in r or room.health.warming:
            f.air.clear()
        elif room.seq != f.seq:
            f.seq = room.seq
            f.air.append((now, r["co2"], r.get("db", 0.0)))

    def _count(self, uid: str, f: Flat, now: float) -> None:
        if self._crowd(uid, f):
            f.guests = max(now, f.guests or now)
        elif f.guests is not None and now - f.guests >= EASE_S and self.hub.occupancy(uid) != "3+":
            f.guests = None

    def _present(self, uid: str) -> bool:
        return any(self.hub.fresh(self.hub.rooms[f"{uid}/{n}"]).get("pir", 0) > 0 for n in ("living", "bedroom"))

    def _hot(self, uid: str) -> bool:
        living = self.hub.fresh(self.hub.rooms[f"{uid}/living"])
        return living.get("pir", 0) > 0 and "t" in living and self.hub.comfort(uid)["vote"] > HOT

    def _empty(self, uid: str) -> bool:
        return not self._present(uid)

    def _crowd(self, uid: str, f: Flat, part: float = 1.0) -> bool:
        if len(f.air) < SOON_N or self.hub.fresh(self.hub.rooms[f"{uid}/living"]).get("pir", 0) <= 0:
            return False
        a = np.array(f.air)
        soon = a[-SOON_N:]
        if soon[-15:, 2].mean() < LOUD_ROOM:
            if len(a) < SURE_N:
                return False
            soon = a
        t = soon[:, 0] - soon[0, 0]
        return t[-1] > 0 and float(np.polyfit(t, soon[:, 1], 1)[0]) > CLIMB * part

    # ---- acting --------------------------------------------------------------
    def _wanted(self, uid: str, f: Flat) -> dict:
        u, want = self.hub.units[uid], dict(f.base)
        if f.why:
            want["fan"] = 1
        if "heat" in f.why:
            fits = next((s for s in (COOL_SET, 25, 24) if comfort.assess(s, 55, ac=True, fan=True, outdoor_mean=self.hub.outdoor["mean"], offset=u.offset)["vote"] <= 0.5), 24)
            want |= {"ac": 1, "set": min(fits, f.base["set"]) if f.base["ac"] else fits}
        if "crowd" in f.why:                                  # five people give off as much heat as a small heater
            f.cooled = f.cooled or self.hub.fresh(self.hub.rooms[f"{uid}/living"]).get("t", 0) >= WARM      # and stays on once it has cooled the room
            if not want["ac"] and f.cooled:
                want |= {"ac": 1, "set": COOL_SET}
            if want["ac"]:
                want["set"] = max(COOLEST, want["set"] - 2)
        return want

    def blocked(self, uid: str) -> str:
        """Why it may not act right now."""
        if self.hub.units[uid].locked or self.hub.danger(uid):
            return "locked"
        return "" if self.hub.can_switch(uid) else "offline"

    def _apply(self, uid: str, why: str = "") -> None:
        f = self.flats[uid]
        if self.blocked(uid):
            return
        if f.base is None:
            f.base = self.settings(uid)
        want, now = self._wanted(uid, f), self.settings(uid)
        if want != now:
            self.switch(uid, want)
        if f.restore and not f.why:
            if f.saving and want != now:
                f.saved = self.hub.clock.wall()
                self._say(uid, "auto_save", {})
            f.base, f.restore, f.cooled, f.saving = None, False, False, False
        if why:
            self._say(uid, f"auto_{why}_{'ac' if want.get('ac') else 'fan'}", {"set": want.get("set", 0)})

    def _say(self, uid: str, key: str, params: dict) -> None:
        self.hub.alert(f"unit:{uid}", key, "info", {"unit": uid, "room": "living"} | params)

    # ---- what the screens show -------------------------------------------------
    def view(self, uid: str) -> dict:
        f, u = self.flats[uid], self.hub.units[uid]
        saved = self.hub.clock.wall() - f.saved < SAVED_S and not u.fan and not u.ac["on"] and not self.hub.incidents(uid)
        return {"on": uid not in self.off, "saved": saved, "paused": self.hub.clock.sim() < f.paused, "why": list(f.why), "blocked": self.blocked(uid) if f.why else ""} | self.settings(uid)
