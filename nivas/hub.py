"""The hub: turns node messages into state, incidents, alerts and triggers.

No network code lives here, so the same class runs on the Pi, in tests and in
the KPI runs. Safety timers use wall time. Climate models use sim time.
"""
import itertools
import json
import math
from collections import deque

import numpy as np

from . import comfort
from .audio import classify
from .health import DEVICE, LEARNED, SAFETY, RoomHealth, Signals, number as _num
from .l0 import CO_CRITICAL, LPG_CRITICAL, co_channel, lpg_channel
from .layout import CORRIDORS, UNITS, ZONES, floor_of, neighbours
from .twin import RoomTwin, occupancy_band

ESCALATE_S = 60.0
ESCALATE_LOUD_S = 30.0
CO_IMMEDIATE = 300.0
OFFLINE_S = 12.0
LOUD_DB, VERY_LOUD_DB = 80, 95
STUFFY_PPM = 1000.0
HISTORY_S = 3 * 3600
TRIGGER_COOLDOWN_S = 30 * 60
NODE_DOWN_S = 3.0          # wait this long before reporting, so a whole flat is one message
MODEL_EVERY_S = 10.0
OWN_WINDOWS = 240         # about 40 minutes of healthy signal before a real sensor gets its own model


RANK = {"ok": 0, "warning": 1, "critical": 2}


class Room:
    def __init__(self, zone) -> None:
        self.zone, self.last, self.seen, self.hw = zone, {}, None, False
        self.hist: deque = deque()
        self.twin = RoomTwin(zone.volume) if zone.room in ("living", "bedroom") else None
        self.levels = {}
        self.limits = {"co": co_channel(), "lpg": lpg_channel()}
        self.health = RoomHealth(zone.room)
        self.down_since = None
        self.down = False            # reported as offline
        self.seq = None
        self.after = None            # (seq, until): ignore older simulated messages still on their way

    def add(self, sim: float, r: dict) -> None:
        self.last = r
        if self.hist and sim - self.hist[-1][0] < 10:
            return
        self.hist.append((sim, r))
        while sim - self.hist[0][0] > HISTORY_S:
            self.hist.popleft()

    def forget(self, device: str, seconds: float = 200) -> None:
        """Take a faulty sensor's recent values out of the history the twin learns from."""
        for t, r in reversed(self.hist):
            if self.hist[-1][0] - t > seconds:
                break
            for k in [k for k in r if DEVICE[k] == device]:
                del r[k]

    def series(self, key: str, seconds: float) -> tuple[np.ndarray, np.ndarray]:
        if not self.hist:
            return np.array([]), np.array([])
        start = self.hist[-1][0] - seconds
        pts = [(t, r[key]) for t, r in reversed(self.hist) if key in r and t >= start][::-1]
        return (np.array([p[0] for p in pts]), np.array([p[1] for p in pts], float)) if pts else (np.array([]), np.array([]))

    def change(self, key: str, seconds: float) -> float:
        """Change over the last `seconds`, using short averages at each end."""
        _, v = self.series(key, seconds)
        if len(v) < 4:
            return 0.0
        k = max(1, len(v) // 8)
        return float(v[-k:].mean() - v[:k].mean())


class Unit:
    def __init__(self, uid: str) -> None:
        self.id = uid
        self.ac = {"on": int(uid.endswith("1")), "set": 24}      # the other flats start with the fan and an open window
        self.fan = int(not self.ac["on"])
        self.offset = 0.0
        self.locked = False
        self.sounds: deque = deque(maxlen=20)
        self.quiet_until = 0.0
        self.promise = None


class Incident:
    _ids = itertools.count(1)

    def __init__(self, unit, room, hazard, level, value, wall, sim) -> None:
        self.id = next(self._ids)
        self.unit, self.room, self.hazard, self.level = unit, room, hazard, level
        self.value = self.peak = value
        self.started, self.sim = wall, sim
        self.stage = "alert"           # alert, paused, escalated, resolved
        self.deadline = None
        self.notified_at = None
        self.node_lost = False
        self.sensor_doubt = False
        self.answered = False          # said OK after help was called; help still comes
        self.summary = None
        self.log = [(0.0, "started")]

    def note(self, wall: float, what: str) -> None:
        self.log.append((round(wall - self.started, 1), what))

    def view(self, wall: float) -> dict:
        left = max(0, math.ceil(self.deadline - wall)) if self.deadline and self.stage in ("alert", "paused") else None
        return {"id": self.id, "unit": self.unit, "room": self.room, "hazard": self.hazard, "level": self.level,
                "value": round(self.value), "peak": round(self.peak), "stage": self.stage, "left": left,
                "age": round(wall - self.started), "node_lost": self.node_lost, "sensor_doubt": self.sensor_doubt, "answered": self.answered, "log": self.log, "at": self.sim,
                "summary": self.summary}


class Hub:
    def __init__(self, clock, publish, *, outdoor: dict | None = None, anomaly=None) -> None:
        self.clock, self.publish, self.anomaly = clock, publish, anomaly
        self.rooms = {z.id: Room(z) for z in ZONES}
        self.units = {u: Unit(u) for u in UNITS}
        self.outdoor = {"t": 31.0, "rh": 60.0, "pm": 32.0, "mean": 27.5} | (outdoor or {})
        self.active: dict[tuple[str, str], Incident] = {}
        self.past: deque = deque(maxlen=100)
        self.alerts: deque = deque(maxlen=200)
        self._alert_id = itertools.count(1)
        self.on_alert = lambda alert: None
        self.on_trigger = lambda unit, room, kind, incident: None
        self._cool: dict[tuple, float] = {}
        self._since: dict[tuple, float] = {}
        self._last_model = 0.0
        self._last_health = 0.0
        self.signals: Signals | None = None
        self._still: dict[str, tuple] = {}
        self._siren_at = 0.0
        self.easing: set[str] = set()      # flats where automatic comfort is already cooling

    # ---- incoming messages -------------------------------------------------
    def ingest(self, topic: str, payload: bytes) -> None:
        parts = topic.split("/")
        if len(parts) != 4 or parts[0] != "nivas":
            return
        _, unit, name, kind = parts
        room = self.rooms.get(f"{unit}/{name}")
        if room is None:
            return
        if kind == "clip":
            sound = classify(payload)      # the clip itself goes no further than this line
            if sound:
                self.heard(unit, name, sound)
            return
        try:
            msg = json.loads(payload)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        if room.after and not msg.get("hw") and self.clock.wall() < room.after[1] and (_num(msg.get("seq")) or 0) <= room.after[0]:
            return
        if kind == "telemetry":
            self._telemetry(room, msg)
        elif kind == "alarm" and msg.get("hazard") in ("co", "lpg"):
            room.seen = self.clock.wall()
            self._level(room, msg["hazard"], msg.get("level"), _num(msg.get("value")))
        elif kind == "status" and msg.get("online") == 0 and room.seen is not None:
            room.seen = min(room.seen, self.clock.wall() - OFFLINE_S - 1)   # broker saw the node drop

    def _telemetry(self, room: Room, msg: dict) -> None:
        wall, hw = self.clock.wall(), bool(msg.get("hw"))
        if hw != room.hw:
            room.health = RoomHealth(room.zone.room)      # different hardware, so start its check-up afresh
            if hw and room.seen is not None:              # and nothing simulated may colour what the real room teaches
                room.hist.clear()
                room.levels, room.limits = {}, {"co": co_channel(), "lpg": lpg_channel()}
                room.twin = RoomTwin(room.zone.volume) if room.twin else None
        was, room.seq = room.seq, _num(msg.get("seq"))
        back = room.seen is not None and (wall - room.seen > OFFLINE_S or (was is not None and room.seq is not None and room.seq < was))
        room.seen, room.hw = wall, hw
        if back:
            self.orders(room)             # it lost power, and its memory of any lock with it
        reading, changes = room.health.observe(wall, msg)
        for device, problem in changes:
            self._sensor(room, device, problem)
        room.add(self.clock.sim(), reading)
        levels = msg.get("lv") if isinstance(msg.get("lv"), dict) else {}
        for hazard in ("co", "lpg"):
            value = _num(msg.get(hazard))                 # raw on purpose: a suspected fault never hides an alarm
            if value is not None:
                own, node = room.limits[hazard].update(value, wall), levels.get(hazard)
                # Two independent checks of the same limits, node and hub. The more serious one counts.
                self._level(room, hazard, max(own, node if isinstance(node, str) and node in RANK else "ok", key=RANK.get), value)

    def _level(self, room: Room, hazard: str, level: str, value: float | None) -> None:
        """React to the level the node decided. The hub never lowers it."""
        if level not in ("ok", "warning", "critical") or value is None:
            return
        room.levels[hazard] = level
        unit = room.zone.unit
        inc = self.active.get((unit, hazard))
        if inc and inc.room == room.zone.room:
            inc.value, inc.peak, inc.node_lost = value, max(inc.peak, value), False
            if level == "critical" and inc.level != "critical":
                self._close(inc, "raised")
                inc = None
            elif level == "ok" and inc.level == "critical":
                self._close(inc, "cleared")
                return
            elif level == "ok" and inc.level == "warning":
                self._close(inc, "cleared")
                return
        if inc is None and level == "critical":
            self.open(unit, room.zone.room, hazard, "critical", value)
        elif inc is None and level == "warning" and hazard == "co":
            self.open(unit, room.zone.room, "co", "warning", value)
        inc = self.active.get((unit, hazard))
        if inc and hazard == "co" and value >= CO_IMMEDIATE and inc.level == "critical" and inc.stage != "escalated":
            self.escalate(inc, "very high level")

    # ---- incidents ---------------------------------------------------------
    def open(self, unit: str, room: str, hazard: str, level: str, value: float) -> Incident:
        wall = self.clock.wall()
        inc = Incident(unit, room, hazard, level, value, wall, self.clock.sim())
        self.active[unit, hazard] = inc
        if level == "critical" or hazard == "noise":
            inc.deadline = wall + ESCALATE_S
        params = {"unit": unit, "room": room, "value": round(value)}
        if unit in self.units:
            self.alert(f"unit:{unit}", f"{hazard}_{level}", level, params, inc)
        if level == "critical" and hazard in ("co", "lpg"):
            for other in neighbours(unit):
                self.alert(f"unit:{other}", f"near_{hazard}", "warning", params, inc)
            if unit.startswith("C"):       # nobody lives in a corridor, so tell security now
                self.escalate(inc, "shared area")
        if hazard == "lpg":
            self._lock(unit, True)
        if level == "critical" and hazard != "noise":
            self._siren(unit)
        if hazard != "noise" and any(wall - w < 30 for w, s in self._sounds(unit)):
            self._hurry(inc)
        self.on_trigger(unit, room, f"{hazard}_{level}", inc)
        return inc

    def _sounds(self, unit: str):
        return self.units[unit].sounds if unit in self.units else ()

    def _hurry(self, inc: Incident) -> None:
        if inc.deadline and inc.stage == "alert":
            sooner = max(self.clock.wall(), inc.started + ESCALATE_LOUD_S)
            if sooner < inc.deadline:
                inc.deadline = sooner
                inc.note(self.clock.wall(), "loud sound, wait shortened")

    def may_hurry(self, inc: Incident) -> bool:
        """The AI may shorten the minute a resident has to answer, but only for a reason the sensors can show."""
        limit = {"co": CO_CRITICAL, "lpg": LPG_CRITICAL}.get(inc.hazard)
        loud = any(self.clock.wall() - w < 30 for w, s in self._sounds(inc.unit))
        return limit is not None and (inc.value >= 1.5 * limit or inc.node_lost or inc.sensor_doubt or loud)

    def escalate(self, inc: Incident, why: str) -> None:
        if inc.stage in ("escalated", "resolved"):
            return
        wall = self.clock.wall()
        inc.stage, inc.notified_at = "escalated", wall
        inc.note(wall, f"escalated: {why}")
        params = {"unit": inc.unit, "room": inc.room, "value": round(inc.value)}
        if inc.unit in self.units:
            self.alert(f"family:{inc.unit}", f"help_{inc.hazard}", "critical", params, inc)
        if inc.hazard != "noise":
            self.alert("manager", f"help_{inc.hazard}", "critical", params, inc)

    def im_ok(self, unit: str) -> bool:
        """The occupant tapped I'm OK in the app. This pauses the call for help.
        It never silences a buzzer or closes a gas incident."""
        wall = self.clock.wall()
        mine = [i for (u, _), i in self.active.items() if u == unit]
        for inc in mine:
            inc.note(wall, "occupant said OK")
            if inc.hazard == "noise":
                self.units[unit].quiet_until = wall + 1800
                if inc.stage == "escalated":      # family was told nobody answered, so tell them someone has
                    self.alert(f"family:{unit}", "said_ok", "info", {"unit": unit}, inc)
                self._close(inc, "occupant is OK")
            elif inc.stage in ("alert", "paused"):
                inc.stage, inc.deadline = "paused", wall + ESCALATE_S
            elif inc.stage == "escalated" and not inc.answered:
                inc.answered = True
                for to in ("manager", f"family:{unit}"):
                    self.alert(to, "said_ok", "info", {"unit": unit}, inc)
        return bool(mine)

    def _close(self, inc: Incident, why: str) -> None:
        wall = self.clock.wall()
        inc.note(wall, why)
        was = inc.stage
        inc.stage = "resolved"
        self.active.pop((inc.unit, inc.hazard), None)
        self.past.appendleft(inc)
        if inc.hazard == "lpg" and why != "raised":
            self._lock(inc.unit, False)
        if inc.level == "critical" and inc.hazard != "noise":
            self._siren(inc.unit)
        if why == "cleared":
            params = {"unit": inc.unit, "room": inc.room}
            if inc.unit in self.units:
                self.alert(f"unit:{inc.unit}", "cleared", "info", params, inc)
            if was == "escalated":
                self.alert("manager", "cleared", "info", params, inc)
                if inc.unit in self.units:
                    self.alert(f"family:{inc.unit}", "cleared", "info", params, inc)

    def _siren(self, unit: str) -> None:
        """Every buzzer in the flat joins in, so an alarm in the bathroom wakes the living room. 0 off, 1 gas, 2 CO."""
        if unit in self.units:
            live = {i.hazard for i in self.danger(unit)}
            sound = json.dumps({"buzz": 2 if "co" in live else int(bool(live))}).encode()
            for room in ("living", "kitchen", "bathroom"):
                self.publish(f"nivas/{unit}/{room}/cmd", sound)

    def _lock(self, unit: str, on: bool) -> None:
        if unit in self.units:
            self.units[unit].locked = on
            for room in ("living", "bedroom"):
                self.publish(f"nivas/{unit}/{room}/cmd", json.dumps({"lock": int(on)}).encode())

    def orders(self, room: Room) -> None:
        """Repeat the current orders to a node that has just come back."""
        z = room.zone
        if z.unit not in self.units or z.room not in ("living", "bedroom"):
            return
        u = self.units[z.unit]
        cmd = {"lock": int(u.locked)} | ({"fan": u.fan, "ac": u.ac["on"], "set": u.ac["set"]} if z.room == "living" and not u.locked else {})
        self.publish(f"nivas/{z.unit}/{z.room}/cmd", json.dumps(cmd).encode())

    def can_switch(self, unit: str) -> bool:
        """The fan and AC hang on the living room node, and a gas alarm locks them."""
        return not self.units[unit].locked and self.online(self.rooms[f"{unit}/living"])

    def danger(self, unit: str) -> list[Incident]:
        """Open CO and gas alarms in this flat."""
        return [i for (u, h), i in self.active.items() if u == unit and h != "noise" and i.level == "critical"]

    def incidents(self, unit: str | None = None) -> list[Incident]:
        """Most dangerous first: a question about a noise must never cover a gas alarm."""
        mine = [i for (u, _), i in self.active.items() if unit in (None, u)]
        return sorted(mine, key=lambda i: (i.hazard == "noise", i.level != "critical", i.started))

    # ---- the Lab wants to see it now -------------------------------------------
    def lost(self, zone: str) -> None:
        """The Lab cut this simulated node's power. A real one is missed after a few silent seconds."""
        room, wall = self.rooms[zone], self.clock.wall()
        if not room.hw and room.seen is not None:
            room.seen, room.down_since = min(room.seen, wall - OFFLINE_S - 1), wall - NODE_DOWN_S

    def look(self, unit: str) -> None:
        """Check this flat now, instead of at the next round."""
        self._nodes(self.clock.wall())
        self._watch(unit, self.clock.sim())

    # ---- the Lab takes a test back ---------------------------------------------
    # A real alarm ends only after 30 s of clean air, and a real sensor is trusted again only after
    # 20 s of good readings. These calls skip that wait, so they refuse any room with a real node.
    def withdraw(self, unit: str) -> None:
        """The test sound."""
        if inc := self.active.get((unit, "noise")):
            self._close(inc, "test ended")

    def end_gas(self, zone: str, hazard: str) -> None:
        room = self.rooms[zone]
        if room.hw:
            return
        room.limits[hazard] = co_channel() if hazard == "co" else lpg_channel()
        room.levels[hazard] = "ok"
        if hazard in room.last:
            room.last = room.last | {hazard: 0.0}
        self._since.pop((room.zone.unit, hazard), None)
        inc = self.active.get((room.zone.unit, hazard))
        if inc and inc.room == room.zone.room:
            self._close(inc, "cleared")

    def end_fault(self, zone: str, device: str | None) -> None:
        """A sensor, or the whole node if no device is given, works again."""
        room, z = self.rooms[zone], self.rooms[zone].zone
        if room.hw:
            return
        if device is None:
            room.seen, room.down_since = self.clock.wall(), None
            self.orders(room)
            if room.down:
                room.down = False
                self.alert(f"unit:{z.unit}", "node_up", "info", {"unit": z.unit, "room": z.room})
        elif room.health.repaired(device):
            self._sensor(room, device, None)

    def rewind(self, zone: str, sim: float) -> None:
        """Forget the air measured since `sim`, so the twin does not learn from a test that was taken back."""
        room = self.rooms[zone]
        if room.hw:
            return
        while len(room.hist) > 1 and room.hist[-1][0] >= sim:
            room.hist.pop()
        for key in [k for k in self._since if k[:2] == (room.zone.unit, room.zone.room)]:
            del self._since[key]

    def alert(self, to: str, key: str, level: str, params: dict, inc: Incident | None = None) -> dict:
        a = {"id": next(self._alert_id), "to": to, "key": key, "level": level, "params": params,
             "incident": inc.id if inc else None, "at": self.clock.sim(), "wall": self.clock.wall()}
        self.alerts.appendleft(a)
        self.on_alert(a)
        return a

    # ---- device health -------------------------------------------------------
    def _sensor(self, room: Room, device: str, problem: str | None) -> None:
        z = room.zone
        params = {"unit": z.unit, "room": z.room, "sensor": device}
        if problem is None:
            inc = self.active.get((z.unit, {"gas": "lpg", "co": "co"}.get(device, "")))
            if inc and inc.room == z.room:
                inc.sensor_doubt = False
            if z.unit in self.units:
                self.alert(f"unit:{z.unit}", "sensor_fixed", "info", params)
            return
        if problem != "suspect":
            room.forget(device)
        level = "warning" if device in SAFETY and problem != "suspect" else "advisory"
        inc = self.active.get((z.unit, {"gas": "lpg", "co": "co"}.get(device, "")))
        if inc and inc.room == z.room:
            inc.sensor_doubt = True                       # the alarm carries on
            inc.note(self.clock.wall(), f"sensor fault during alarm: {problem}")
        if z.unit in self.units:
            self.alert(f"unit:{z.unit}", f"fault_{problem}", level, params)
        self.alert("manager", "unit_fault", level, params)
        self.on_trigger(z.unit, z.room, f"fault_{problem}:{device}", None)

    def _nodes(self, wall: float) -> None:
        for uid in self.all_units():
            rooms = [r for r in self.rooms.values() if r.zone.unit == uid and r.seen is not None]
            for r in rooms:
                if self.online(r):
                    r.down_since = None
                    if r.down:
                        r.down = False
                        if uid in self.units:
                            self.alert(f"unit:{uid}", "node_up", "info", {"unit": uid, "room": r.zone.room})
                elif r.down_since is None:
                    r.down_since = wall
            new = [r for r in rooms if r.down_since is not None and not r.down and wall - r.down_since >= NODE_DOWN_S]
            if not new:
                continue
            for r in new:
                r.down = True
            whole = len(rooms) > 1 and all(r.down for r in rooms)
            for r in new[:1] if whole else new:
                gas = whole or bool(SAFETY & set(r.health.devices()))
                key, level = "flat_down" if whole else "node_down", "warning" if gas else "advisory"
                params = {"unit": uid, "room": r.zone.room}
                if uid in self.units:
                    self.alert(f"unit:{uid}", key, level, params)
                self.alert("manager", "unit_flat" if whole else "unit_node", level, params)
                self.on_trigger(uid, r.zone.room, key, None)

    def _signals(self, rooms=None) -> None:
        """Does each signal still look healthy? One batch per sensor type keeps this light on the Pi."""
        for k in LEARNED:
            rows, who = [], []
            for r in rooms or self.rooms.values():
                h = r.health
                gas = {"co": "co", "lpg": "lpg"}.get(k)
                if k not in h.expected or not self.online(r) or h.warming or (gas and r.levels.get(gas, "ok") != "ok"):
                    h.odd.pop(k, None)
                    continue
                if (w := h.texture(k)) is None:
                    continue
                if r.hw:
                    self._own(h, k, w)
                else:
                    rows.append(w)
                    who.append(h)
            for h, odd in zip(who, self.signals.odd(k, rows) if self.signals else ()):
                h.odd[k] = h.odd.get(k, 0) + 1 if odd else 0

    @staticmethod
    def _own(h: RoomHealth, k: str, w: list[float]) -> None:
        """Real sensors differ, so each learns its own normal before the model may judge it."""
        mine = h.own.setdefault(k, [])
        if isinstance(mine, Signals):
            h.odd[k] = h.odd.get(k, 0) + 1 if mine.odd(k, [w])[0] else 0
        elif DEVICE[k] not in h.faults:
            mine.append(w)
            if len(mine) >= OWN_WINDOWS:
                h.own[k] = Signals().fit(k, mine)

    def _compare(self, uid: str, wall: float) -> None:
        """A thermometer far from every other room in the flat is wrong, not unlucky."""
        every = [self.rooms[f"{uid}/{n}"] for n in ("living", "bedroom", "kitchen", "bathroom")]
        for real in (False, True):            # a simulated room is no evidence about a real thermometer
            self._compare_rooms([r for r in every if r.hw is real], wall)

    def _compare_rooms(self, rooms: list[Room], wall: float) -> None:
        temps = {r.zone.id: list(r.health.buf["t"])[-1] for r in rooms if self.online(r) and r.health.buf["t"] and list(r.health.buf["t"])[-1] is not None}
        for r in rooms:
            others = [v for z, v in temps.items() if z != r.zone.id]
            off = r.zone.id in temps and len(others) >= 2 and abs(temps[r.zone.id] - float(np.median(others))) > 12
            (r.health.wrong.add if self._held((r.zone.id, "wrong"), off, wall, 60) else r.health.wrong.discard)("t")
        self._stuck_climate(rooms, wall)

    def _stuck_climate(self, rooms: list[Room], wall: float) -> None:
        """A DHT11 can rightly show one value for hours. It is stuck only if the rest of the flat has moved on without it."""
        now = {r.zone.id: (r.last["t"], r.last["rh"]) if self.online(r) and "t" in r.last and "rh" in r.last else None for r in rooms}
        for r in rooms:
            z, h = r.zone.id, r.health
            mine = (h.buf["t"][-1], h.buf["rh"][-1]) if h.buf["t"] and h.buf["rh"] else None
            others = [v for o, v in now.items() if o != z and v]
            if not self.online(r) or mine is None or None in mine or len(others) < 2:
                self._still.pop(z, None)
                continue
            mid = tuple(np.median(np.array(others), 0))
            was = self._still.get(z)
            if was is None or was[0] != mine or was[2] != len(others):
                self._still[z] = (mine, mid, len(others))
                h.stuck.difference_update(("t", "rh"))
                moved = False
            else:
                moved = abs(mid[0] - was[1][0]) >= 3 or abs(mid[1] - was[1][1]) >= 12
            if self._held((z, "stuck"), moved, wall, 60):
                h.stuck.update(("t", "rh"))

    def devices(self, uid: str) -> dict:
        """What the app shows: each node, and each sensor on it."""
        out = {}
        for r in self.rooms.values():
            if r.zone.unit != uid:
                continue
            up = self.online(r)
            node = "absent" if r.seen is None else "ok" if up else "offline"
            h = r.health
            out[r.zone.room] = {"node": node, "sensors": {
                d: "offline" if not up else h.faults.get(d) or ("warming" if h.warming and d in ("gas", "co", "air") else "ok") for d in h.devices()}}
        return out

    def expect(self, zone: str) -> None:
        """A node known from before a restart. If it stays silent, it is reported."""
        if zone in self.rooms:
            self.rooms[zone].seen, self.rooms[zone].hw = self.clock.wall(), True

    def fresh(self, room: Room) -> dict:
        """Readings that can be trusted right now."""
        return room.last if self.online(room) else {}

    # ---- sound -------------------------------------------------------------
    def heard(self, unit: str, room: str, s: dict) -> None:
        u, wall = self.units.get(unit), self.clock.wall()
        if u is None or s["db"] < LOUD_DB:
            return
        u.sounds.append((wall, s))
        for (iu, hazard), inc in list(self.active.items()):
            if iu == unit and hazard != "noise":
                self._hurry(inc)
        recent = [x["db"] for w, x in u.sounds if wall - w <= 30]
        rising = len(recent) >= 3 and recent[-1] > recent[-2] > recent[-3]
        worrying = s["db"] >= VERY_LOUD_DB or (s["label"] in ("alarm", "voice") and rising) or len(recent) >= 6
        if worrying and wall >= u.quiet_until and (unit, "noise") not in self.active:
            self.open(unit, room, "noise", "warning", s["db"])

    # ---- time --------------------------------------------------------------
    def tick(self) -> None:
        wall, sim = self.clock.wall(), self.clock.sim()
        for inc in list(self.active.values()):
            room = self.rooms[f"{inc.unit}/{inc.room}"]
            if room.seen is not None and wall - room.seen > OFFLINE_S and not inc.node_lost:
                inc.node_lost = True          # silence during an alarm is not good news
                inc.note(wall, "node stopped reporting")
            if inc.deadline and wall >= inc.deadline and inc.stage in ("alert", "paused"):
                if inc.stage == "paused":     # they said OK a minute ago and it is still dangerous: ask again
                    inc.stage, inc.deadline = "alert", wall + ESCALATE_S
                    inc.note(wall, "still dangerous, asked again")
                    self.alert(f"unit:{inc.unit}", "ask_again", "critical",
                               {"unit": inc.unit, "room": inc.room, "value": round(inc.value)}, inc)
                else:
                    self.escalate(inc, "no reply")
        if wall - self._siren_at >= 20:       # a node falls silent by itself if the hub stops repeating this
            self._siren_at = wall
            for uid in {u for u, _ in self.active}:
                if self.danger(uid):
                    self._siren(uid)
        self._nodes(wall)
        if wall - self._last_health >= MODEL_EVERY_S:
            self._last_health = wall
            self._signals()
            for uid in UNITS:
                self._compare(uid, wall)
        if sim - self._last_model >= 10:
            self._last_model = sim
            for room in self.rooms.values():
                if room.twin and "co2" in self.fresh(room):
                    self._learn(room)
            for uid in UNITS:
                self._watch(uid, sim)

    def _learn(self, room: Room) -> None:
        start = room.hist[-1][0] - 900
        pts = [(t, r["co2"]) for t, r in room.hist if t >= start and "co2" in r]
        if pts:
            t, c = np.array(pts, float).T
            room.twin.update(t, c)

    def _held(self, key: tuple, condition: bool, sim: float, seconds: float) -> bool:
        if not condition:
            self._since.pop(key, None)
            return False
        return sim - self._since.setdefault(key, sim) >= seconds

    def _fire(self, unit: str, room: str, kind: str, sim: float) -> None:
        if sim >= self._cool.get((unit, kind), 0):
            self._cool[unit, kind] = sim + TRIGGER_COOLDOWN_S
            self.on_trigger(unit, room, kind, None)

    def _watch(self, uid: str, sim: float) -> None:
        kitchen = self.rooms[f"{uid}/kitchen"]
        lpg = self.fresh(kitchen).get("lpg", 0.0)
        if (uid, "lpg") not in self.active and self._held((uid, "lpg"), lpg >= 800, sim, 60):
            if self.judge_gas(uid) == "leak":             # a stuck sensor is reported by the health check
                self.open(uid, "kitchen", "lpg", "warning", lpg)
        inc = self.active.get((uid, "lpg"))
        if inc and inc.level == "warning" and "lpg" in self.fresh(kitchen) and lpg < 600:
            self._close(inc, "cleared")
        if any(u == uid for u, _ in self.active):
            return                            # safety first: no comfort tips during an incident
        for name in ("living", "bedroom"):
            room = self.rooms[f"{uid}/{name}"]
            if not room.last or not self.online(room):
                continue
            if self._held((uid, name, "stuffy"), room.last.get("co2", 0) >= STUFFY_PPM, sim, 120):
                self._fire(uid, name, "stuffy", sim)
            present = room.last.get("pir", 0) > 0
            if self._held((uid, name, "hot"), present and self.comfort_known(uid, name) and self.comfort(uid, name)["vote"] > 1.0, sim, 0 if uid in self.easing else 300):      # say why at once when NIVAS has just stepped in
                self._fire(uid, name, "humid_heat", sim)
            if self.anomaly and self._held((uid, name, "odd"), self.anomaly.odd(room), sim, 300):
                self._fire(uid, name, "unusual", sim)

    def judge_gas(self, uid: str) -> str:
        """LPG between warning and critical: a leak or just cooking?"""
        k = self.rooms[f"{uid}/kitchen"]
        rise = k.change("lpg", 120) / 2                       # ppm per minute
        cooking = k.change("t", 600) > 0.5 or k.change("rh", 600) > 5
        if rise > 60 and not cooking:
            return "leak"
        if cooking and k.last.get("lpg", 0) < 1500:
            return "cooking"
        return "leak"

    # ---- derived state -----------------------------------------------------
    def online(self, room: Room) -> bool:
        return room.seen is not None and self.clock.wall() - room.seen <= OFFLINE_S

    def _climate(self, uid: str, name: str) -> dict:
        """This room's temperature and humidity, or the nearest working room's if its sensor is down."""
        for n in dict.fromkeys((name, "living", "bedroom", "kitchen")):
            r = self.fresh(self.rooms[f"{uid}/{n}"])
            if "t" in r and "rh" in r:
                return r
        return {}

    def comfort_known(self, uid: str, name: str = "living") -> bool:
        return bool(self._climate(uid, name))

    def comfort(self, uid: str, name: str = "living", **override) -> dict:
        u, r = self.units[uid], self._climate(uid, name)
        ac = bool(u.ac["on"])
        args = {"t": r.get("t", 27.0), "rh": r.get("rh", 55.0), "ac": ac, "fan": bool(u.fan)} | override
        return comfort.assess(args.pop("t"), args.pop("rh"), outdoor_mean=self.outdoor["mean"], offset=u.offset, **args)

    def people(self, uid: str) -> float:
        """People in the whole flat. CO2 drifts through open doors, so one room alone reads low."""
        living, bedroom = self.rooms[f"{uid}/living"], self.rooms[f"{uid}/bedroom"]
        shared = self.rooms[f"{uid}/kitchen"].zone.volume / living.zone.volume   # no CO2 sensor there; mixes with living
        return living.twin.people() * (1 + shared) + bedroom.twin.people()

    def occupancy(self, uid: str) -> str:
        rooms = [self.fresh(self.rooms[f"{uid}/{n}"]) for n in ("living", "bedroom")]
        if not any("co2" in r for r in rooms) or not any("pir" in r for r in rooms):
            return "unknown"
        # The radar sees people who sit still. Ten quiet minutes in both rooms, with CO2 not climbing, means nobody is home.
        present = False
        for n in ("living", "bedroom"):
            room = self.rooms[f"{uid}/{n}"]
            _, seen = room.series("pir", 600)
            present = present or bool(len(seen) and seen.max() > 0) or room.change("co2", 600) > 40
        return occupancy_band(self.people(uid), present)

    def risk(self, unit: str) -> tuple[int, str]:
        """0-100 and a status word. Used to rank flats for the manager."""
        incs = [i for (u, _), i in self.active.items() if u == unit]
        if any(i.level == "critical" for i in incs):
            return 100, "critical"
        if incs:
            return 70, "warning"
        rooms = [r for z, r in self.rooms.items() if z.startswith(unit + "/")]
        gas = lambda r: bool(SAFETY & set(r.health.devices()))
        down = [r for r in rooms if r.seen is not None and not self.online(r)]
        if down:
            return (60 if any(gas(r) for r in down) else 40), "offline"
        faults = {d for r in rooms for d, p in r.health.faults.items() if p != "suspect"}
        if faults:
            return (55 if faults & SAFETY else 35), "fault"
        co2 = max((self.fresh(r).get("co2", 0) for r in rooms), default=0)
        return (25, "stuffy") if co2 >= STUFFY_PPM else (min(20, int(co2 / 60)), "good")

    def all_units(self) -> list[str]:
        return UNITS + CORRIDORS


__all__ = ["Hub", "Incident", "floor_of"]
