"""Wires everything together: broker, MQTT, simulator, hub, copilot, push and live views."""
import asyncio
import json
import logging
from collections import deque

import aiomqtt
import httpx

from . import config, health, trained
from .autopilot import Autopilot
from .ai.copilot import Copilot
from .ai.story import is_fault
from .ai.llm import Groq, Ollama
from .clock import Clock, ManualClock
from .hub import Hub
from . import scenes
from .layout import CORRIDORS, HEIGHT, ROOMS, UNITS, ZONES
from .push import Push
from .sim.nodes import Simulator
from .store import Store

log = logging.getLogger("nivas")
TICK = 0.25


FIXES = {"offline": ("living", None), "unplug": ("kitchen", "gas"), "garbage": ("living", "air"), "loose": ("living", "air")}
ENDS = {"lpg": ("lpg_",), "co": ("co_",), "crash": ("noise_",), "guests": ("stuffy", "unusual"), "cooking": ("stuffy", "unusual"), "heat": ("humid_heat", "unusual"),
        "offline": ("node_down", "flat_down"), "unplug": ("fault_",), "garbage": ("fault_",), "loose": ("fault_",)}      # which advice each scene takes with it

BURST = 60          # readings a broken sensor in the Lab sends at once


class Runtime:
    def __init__(self) -> None:
        self.clock, self.store = Clock(), Store()
        self.push = Push(self.store)
        self.out: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self.sim_out: asyncio.Queue = asyncio.Queue(maxsize=5000)
        self.hub = Hub(self.clock, lambda t, p: self._put(self.out, (t, p)))
        self.sim = Simulator(lambda t, p: self._put(self.sim_out, (t, p))) if config.DEMO else None
        if self.sim:
            self.sim.on_switch = self._switched
        self.auto = Autopilot(self.hub, self._set)
        self.http = httpx.AsyncClient()
        self.groq = Groq(self.http)
        self.copilot = Copilot(self.hub, self.groq, Ollama(self.http), lambda c: self._send({"type": "card", "card": c}, c["unit"]))
        self.hub.on_alert, self.hub.on_trigger = self._alert, self._trigger
        self.sockets: dict = {}
        self.crashed: dict[str, float] = {}      # flat -> when the Lab last played its crash
        self.sending: set = set()       # sockets still taking the last state
        self.rev = 0                    # counts button presses, so a screen knows when its own has landed
        self.tasks: set[asyncio.Task] = set()
        self.mqtt_ok = self.local_ok = False
        self.pending: deque = deque()
        self.errors: deque = deque(maxlen=2000)
        self.help_times: deque = deque(maxlen=200)
        self._stored: dict[str, float] = {}

    @staticmethod
    def _put(q: asyncio.Queue, item) -> None:
        try:
            q.put_nowait(item)
        except asyncio.QueueFull:
            log.warning("queue full, dropping a message")

    def spawn(self, coro) -> asyncio.Task:
        t = asyncio.create_task(coro)
        self.tasks.add(t)
        t.add_done_callback(self._done)
        return t

    def _done(self, t: asyncio.Task) -> None:
        self.tasks.discard(t)
        if not t.cancelled() and t.exception():
            log.error("background task failed", exc_info=t.exception())

    # ---- lifecycle ---------------------------------------------------------
    async def start(self) -> None:
        self.broker = None
        if not self.sim:
            for zone in self.store.real_zones():      # nodes that were here before a restart must come back
                self.hub.expect(zone)
        host = config.MQTT_HOST
        if not host:
            from amqtt.broker import Broker
            logging.getLogger("amqtt").setLevel(logging.WARNING)
            logging.getLogger("transitions").setLevel(logging.WARNING)
            self.broker = Broker({"listeners": {"default": {"type": "tcp", "bind": f"127.0.0.1:{config.MQTT_PORT}"}},
                                  "plugins": {"amqtt.plugins.authentication.AnonymousAuthPlugin": {"allow_anonymous": True}}})
            await self.broker.start()
            host = "127.0.0.1"
        self.spawn(self._mqtt(host, "nivas-hub", ("nivas/+/+/telemetry", "nivas/+/+/alarm", "nivas/+/+/clip", "nivas/+/+/status"),
                              self.out, self._ingest, True))
        if self.sim:
            self.spawn(self._mqtt(host, "nivas-sim", ("nivas/+/+/cmd",), self.sim_out, self.sim.command, False))
        if self.sim:
            self._warm()
        self.spawn(self._loop())
        self.spawn(self._broadcast())
        self.spawn(self._train())

    async def stop(self) -> None:
        for t in list(self.tasks):
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        await self.http.aclose()
        if self.broker:
            await self.broker.shutdown()

    def _warm(self) -> None:
        """Give the simulated evening an hour of history, so charts and the twin start with something to show."""
        real, past = self.hub.clock, ManualClock()
        sim0, wall0 = real.sim() - 3600, real.wall() - 3600
        past.sim, past.wall = lambda: sim0 + past.t, lambda: wall0 + past.t
        past.t, self.hub.clock, publish = 0.0, past, self.sim._publish
        alert, trigger = self.hub.on_alert, self.hub.on_trigger
        self.hub.on_alert, self.hub.on_trigger = lambda a: None, lambda *a: None
        models = self.hub.signals, self.hub.anomaly      # no need to score the made-up hour, and it takes seconds
        self.hub.signals = self.hub.anomaly = None
        for n in self.sim.nodes.values():
            n.publish = self.hub.ingest
        while past.wall() + 10 <= real.wall():           # right up to now, however long a small computer needs for this
            past.t += 10
            self.sim.advance(10)
            self.sim.poll(past.sim(), True)
            self.hub.tick()
        for n in self.sim.nodes.values():
            n.publish = publish
        self.hub.clock, self.hub.on_alert, self.hub.on_trigger = real, alert, trigger
        self.hub.signals, self.hub.anomaly = models
        self.hub.alerts.clear()

    async def _train(self) -> None:
        self.hub.signals, self.hub.anomaly = await asyncio.to_thread(trained.load)

    async def _mqtt(self, host, name, topics, queue, handler, main) -> None:
        while True:
            try:
                async with aiomqtt.Client(host, config.MQTT_PORT, identifier=name, username=config.MQTT_USER or None,
                                          password=config.MQTT_PASSWORD or None, keepalive=20) as client:
                    for topic in topics:
                        await client.subscribe(topic, qos=1)
                    if main:
                        self.mqtt_ok = True

                    async def pump():
                        while True:
                            topic, payload = await queue.get()
                            urgent = topic.endswith(("/alarm", "/cmd"))
                            await client.publish(topic, payload, qos=1 if urgent else 0)
                    sender = asyncio.create_task(pump())
                    try:
                        async for m in client.messages:
                            try:
                                handler(str(m.topic), m.payload)
                            except Exception:
                                log.exception("could not handle a message on %s", m.topic)
                    finally:
                        sender.cancel()
            except aiomqtt.MqttError as e:
                if main:
                    self.mqtt_ok = False
                log.warning("MQTT %s: %s. Retrying.", name, e)
                await asyncio.sleep(2)

    def _real(self, zone: str, payload: bytes) -> None:
        """A real node speaks. The first time, it takes its room over from the simulator for good."""
        if b'"hw":1' not in payload and b'"hw": 1' not in payload:
            return
        try:
            r = json.loads(payload)
        except ValueError:
            return
        r = {k: v for k in ("t", "rh", "co2", "co", "lpg") if (v := health.number(r.get(k))) is not None}
        if zone in self.sim.skip:
            self.sim.follow(zone, r)
            return
        unit, room = zone.split("/")
        for key in self.playing(unit) if unit in UNITS else ():
            if room in scenes.NEEDS[key]:
                self.scene(unit, key, False)
        self.sim.take_over(zone, r)
        log.info("real node connected: %s", zone)

    def _ingest(self, topic: str, payload: bytes) -> None:
        if self.sim and topic.endswith("/telemetry") and (zone := "/".join(topic.split("/")[1:3])) in self.sim.nodes:
            self._real(zone, payload)
        self.hub.ingest(topic, payload)
        if topic.endswith("/telemetry"):
            zone = "/".join(topic.split("/")[1:3])
            room = self.hub.rooms.get(zone)
            if room is None:
                return
            now = self.clock.sim()
            if now - self._stored.get(zone, 0) >= (10 if room.hw else 60):
                self._stored[zone] = now
                self.store.reading(now, zone, room.hw, room.last)

    # ---- loops -------------------------------------------------------------
    async def _loop(self) -> None:
        last, n = self.clock.sim(), 0
        while True:
            await asyncio.sleep(TICK)
            now = self.clock.sim()
            if self.sim:
                self.sim.advance(max(0.0, min(now - last, 120)))
                self.sim.poll(now, n % 4 == 0)
            last, n = now, n + 1
            self.hub.tick()
            if n % 4 == 0:
                self.auto.tick()
            self._promises(now)
            if n % 40 == 0:
                self._score_forecasts(now)
            if n % 120 == 1:
                self.local_ok = await self.copilot.ollama.ready()
            if n % 14400 == 0:
                self.store.prune(now - 3 * 86400)

    def _promises(self, now: float) -> None:
        """Advice that checks itself: did CO2 do what we said it would?"""
        for uid, u in self.hub.units.items():
            p = u.promise
            if p and now >= p["due"]:
                u.promise = None
                value = self.hub.fresh(self.hub.rooms[f"{uid}/{p['room']}"]).get("co2")
                if value is None:
                    continue
                kept = value <= p["target"] * 1.08
                self.hub.alert(f"unit:{uid}", "promise_kept" if kept else "promise_missed", "info", {"unit": uid, "room": p["room"], "value": round(value)})

    def _score_forecasts(self, now: float) -> None:
        while self.pending and self.pending[0][0] <= now:
            due, zone, guess = self.pending.popleft()
            r = self.hub.rooms[zone]
            if now - due < 120 and r.last.get("co2"):
                self.errors.append(abs(guess - r.last["co2"]) / r.last["co2"])
        for zone, r in self.hub.rooms.items():
            if r.twin and r.twin.now and "co2" in self.hub.fresh(r) and len(r.hist) > 30:
                self.pending.append((now + 900, zone, r.twin.forecast(15)))

    async def _broadcast(self) -> None:
        while True:
            await asyncio.sleep(1)
            self.refresh()

    def refresh(self) -> None:
        """Sends everyone the current state. A phone still busy with the last one is skipped, so it never delays the rest."""
        for ws, who in list(self.sockets.items()):
            if ws not in self.sending:
                self.sending.add(ws)
                self.spawn(self._state(ws, who))

    async def _state(self, ws, who: str) -> None:
        try:
            await self._to(ws, {"type": "state", "state": self.view(who)})
        finally:
            self.sending.discard(ws)

    def pressed(self) -> int:
        """Call after any button press: every open screen shows the result now, not at the next tick."""
        self.rev += 1
        self.refresh()
        return self.rev

    async def _to(self, ws, msg: dict) -> None:
        try:
            await asyncio.wait_for(ws.send_text(json.dumps(msg, ensure_ascii=False)), 3)
        except Exception:
            self.sockets.pop(ws, None)

    def _send(self, msg: dict, unit: str) -> None:
        for ws, who in list(self.sockets.items()):
            if who in (f"unit:{unit}", f"family:{unit}"):
                self.spawn(self._to(ws, msg))

    # ---- hub callbacks -----------------------------------------------------
    def _alert(self, a: dict) -> None:
        if a["key"].startswith("help_"):
            inc = next((i for i in self.hub.active.values() if i.id == a["incident"]), None)
            if inc and not inc.unit.startswith("C"):
                self.help_times.append(self.clock.wall() - inc.started)
        for ws, who in list(self.sockets.items()):
            if who == a["to"]:
                self.spawn(self._to(ws, {"type": "alert", "alert": a}))
        self.spawn(asyncio.to_thread(self.push.send, a))
        if a["incident"]:
            for inc in [*self.hub.active.values(), *self.hub.past]:
                if inc.id == a["incident"]:
                    self.store.incident(f"{inc.sim:.0f}-{inc.id}", inc.view(self.clock.wall()))
                    break

    def _trigger(self, unit: str, room: str, kind: str, inc) -> None:
        if unit not in UNITS:
            return
        told = is_fault(kind) or (kind == "humid_heat" and unit in self.hub.easing)      # the health check or automatic comfort already has
        if inc is None and not told:
            self.hub.alert(f"unit:{unit}", kind, "advisory", {"unit": unit, "room": room})
        self.spawn(self.copilot.handle(unit, room, kind, inc))

    # ---- commands ----------------------------------------------------------
    def control(self, unit: str, cmd: dict) -> bool:
        """A resident switches the fan or AC. Refused while a gas alarm holds the lockout or the node is down."""
        if not self.hub.can_switch(unit):
            return False
        self.auto.manual(unit)
        self._set(unit, cmd)
        return True

    def _set(self, unit: str, cmd: dict) -> None:
        u = self.hub.units[unit]
        if "fan" in cmd:
            u.fan = int(cmd["fan"])
        if "ac" in cmd:
            u.ac["on"] = int(cmd["ac"])
        if "set" in cmd:
            u.ac["set"] = int(cmd["set"])
        self._put(self.out, (f"nivas/{unit}/living/cmd", json.dumps({"fan": u.fan, "ac": u.ac["on"], "set": u.ac["set"]}).encode()))

    def act(self, unit: str, card: dict, action: str) -> bool:
        p = card["params"].get(action)
        if p is None:
            return False
        room = card["room"] if card["room"] in ("living", "bedroom") else "living"
        if action in ("open_window", "close_window"):
            self.hub.rooms[f"{unit}/{room}"].twin.tell(int(action == "open_window"), self.clock.sim())
            self._put(self.out, (f"nivas/{unit}/{room}/cmd", json.dumps({"window": int(action == "open_window")}).encode()))
            if "minutes" in p:
                self.hub.units[unit].promise = {"due": self.clock.sim() + p["minutes"] * 60 + 60, "target": p["target"], "room": room}
        elif action == "fan_on":
            return self.control(unit, {"fan": 1})
        elif action in ("ac_on", "ac_save"):
            return self.control(unit, {"ac": 1, "set": p["set"]} | ({"fan": 1} if action == "ac_save" else {}))
        return True

    # ---- Lab scenes --------------------------------------------------------
    def scene(self, unit: str, key: str, on: bool) -> None:
        h, u = self.hub, self.hub.units[unit]
        if key == "crash":
            if on:
                u.quiet_until = 0.0
                self.crashed[unit] = self.clock.wall()
                self.sim.scenes[unit].discard("crash")       # it may have been answered, so allow another
            else:
                h.withdraw(unit)
                u.quiet_until = max(u.quiet_until, self.clock.wall() + 2)      # its sound may still be on the way
        mine = self.auto.settings(unit)
        if not scenes.switch(self.sim, unit, key, on):
            return
        if key == "guests":
            self.auto.guests(unit, on)
        if not on:
            self._undo(unit, key)
            if why := {"guests": "crowd", "heat": "heat"}.get(key):
                self.auto.release(unit, why, save=True)
        else:
            flat = self.auto.flats[unit]
            flat.paused = 0.0
            if key == "heat" and flat.base is None:       # the scene switches the AC off; the resident did not
                flat.base = mine
            if why := {"guests": "crowd", "heat": "heat"}.get(key):
                self.auto.start(unit, why)
        if on:                                               # a fresh test deserves fresh advice, not the usual 30 minute pause
            for k in [k for k in h._cool if k[0] == unit]:
                del h._cool[k]
            self._report(unit, key)

    def _report(self, unit: str, key: str) -> None:
        """Switched on in the Lab means now: the simulated nodes report in this same moment, and the hub looks at once.
        A broken sensor sends its next minute of readings in one go. The usual checks still have to find the fault."""
        h, (broken, device) = self.hub, FIXES.get(key, (None, None))
        for name in ROOMS:
            zid = f"{unit}/{name}"
            node, room = self.sim.nodes[zid], h.rooms[zid]
            if zid in self.sim.skip:
                continue
            for _ in range(BURST if name == broken and device else 1):
                if node.online:
                    node.seq += 1
                    h.ingest(node.topic("telemetry"), node.packet(node.read()))
                if name != broken or device in room.health.faults:
                    break
                if key == "loose":
                    h._signals([room])
            if not node.online:
                h.lost(zid)
            room.after = node.seq, self.clock.wall() + 5      # older readings may still be on their way
            node.seq += 1
        h.look(unit)

    def _undo(self, unit: str, key: str) -> None:
        """Switched off in the Lab means over now: the air, the alarm and any fault clear in the same moment."""
        h, s = self.hub, self.sim
        scenes.undo(s, unit, key)
        for zid, node in s.nodes.items():                    # readings from before this moment no longer count
            if zid.startswith((f"{unit}/", f"C{unit[0]}/")):
                h.rooms[zid].after = node.seq, self.clock.wall() + 5
                node.seq += 1
        if key in scenes.GAS:
            for zid in s.nodes:
                if zid.startswith(f"{unit}/") or (zid == f"C{unit[0]}/corridor" and not any(key in s.scenes[v] for v in UNITS if v[0] == unit[0])):
                    h.end_gas(zid, key)
        if key in FIXES:
            room, device = FIXES[key]
            h.end_fault(f"{unit}/{room}", device)
        if key in scenes.AIR and not s.scenes[unit] & scenes.AIR:
            for room in ("living", "bedroom", "kitchen", "bathroom"):
                h.rewind(f"{unit}/{room}", self.clock.sim() - (s.t - s.before[unit][0]))
            h.units[unit].promise = None
            self.pending = deque(p for p in self.pending if not p[1].startswith(f"{unit}/"))      # the forecast could not know the Lab would reset the air
        gone = ENDS.get(key, ())
        for card in [c for c in self.copilot.cards if c["unit"] == unit and not c["question"] and c["kind"].startswith(gone)] if gone else ():
            if key not in FIXES or card["room"] == FIXES[key][0]:
                self.copilot.cards.remove(card)

    def _switched(self, unit: str) -> None:
        """Someone in the simulated flat used the fan or AC switch."""
        u, i = self.hub.units[unit], self.sim.index(unit, "living")
        u.fan, u.ac["on"] = int(self.sim.b.u["fan"][i]), int(self.sim.b.u["ac"][i])

    def clear_scenes(self, unit: str) -> None:
        for key in self.playing(unit):
            self.scene(unit, key, False)

    def playing(self, unit: str) -> list[str]:
        """Which scenes are on. A crash is a moment, so it counts only while its question is open."""
        on = set(self.sim.scenes[unit])
        if (unit, "noise") not in self.hub.active and self.clock.wall() - self.crashed.get(unit, -99) > 4:
            on.discard("crash")
        return [k for k in scenes.SCENES if k in on]

    def reset(self) -> None:
        self.clock.set_speed(1)
        self.crashed.clear()
        self.sim.reset()
        fresh = Hub(self.clock, self.hub.publish, anomaly=self.hub.anomaly)
        fresh.signals = self.hub.signals
        fresh.on_alert, fresh.on_trigger = self._alert, self._trigger
        for zone in self.sim.skip:
            fresh.rooms[zone] = self.hub.rooms[zone]
        self.hub = self.copilot.hub = fresh
        self.auto.reset(fresh)
        self.copilot.cards.clear()
        self.pending.clear()
        self._warm()
        self.groq.online = True

    # ---- views -------------------------------------------------------------
    def view(self, who: str) -> dict:
        kind, _, unit = who.partition(":")
        base = {"rev": self.rev, "now": self.clock.sim(), "speed": self.clock.speed, "outdoor": self.hub.outdoor, "who": who,
                "alerts": [a for a in self.hub.alerts if a["to"] == who][:20],
                "system": {"mqtt": self.mqtt_ok, "local": self.local_ok, "groq": self.groq.configured and self.groq.online}}
        return base | (self._building() if kind == "manager" else self._flat(unit, kind))

    def _flat(self, unit: str, kind: str) -> dict:
        h, u, wall = self.hub, self.hub.units[unit], self.clock.wall()
        rooms = {}
        for name in ROOMS:
            r = h.rooms[f"{unit}/{name}"]
            rooms[name] = {k: round(v, 1) for k, v in r.last.items() if k != "seq"} | {"online": h.online(r), "real": r.hw} | ({"window": r.twin.window} if r.twin and "co2" in h.fresh(r) else {})
        living = h.rooms[f"{unit}/living"]
        comfort = h.comfort(unit) if h.comfort_known(unit) else None
        seen = [r["co2"] for n in ("living", "bedroom") if "co2" in (r := h.fresh(h.rooms[f"{unit}/{n}"]))]
        co2 = max(seen, default=None)                 # unknown is never shown as good
        air = None if co2 is None else max(0, min(100, round(100 - max(0, co2 - 600) / 14)))
        f = living.twin.forecast(15) if "co2" in h.fresh(living) else None
        near = [{"unit": i.unit, "hazard": i.hazard} for i in h.active.values()
                if i.unit != unit and i.hazard != "noise" and i.level == "critical" and any(a["incident"] == i.id and a["to"] == f"unit:{unit}" for a in h.alerts)]
        return {"unit": unit, "rooms": rooms, "comfort": comfort, "air": air, "co2": None if co2 is None else round(co2), "devices": h.devices(unit), "ready": any(r.seen is not None for z, r in h.rooms.items() if z.startswith(unit + "/")), "occupancy": h.occupancy(unit), "guests": self.auto.flats[unit].guests is not None,
                "forecast": round(f) if f else None, "ac": u.ac, "fan": u.fan, "locked": u.locked,
                "auto": self.auto.view(unit), "private": unit in self.copilot.private, "offset": u.offset, "near": near, "status": h.risk(unit)[1],
                "incidents": [i.view(wall) for i in h.incidents(unit)],
                "history": [i.view(wall) for i in h.past if i.unit == unit and i.log[-1][1] != "raised"][:10],
                "cards": [c for c in self.copilot.cards if c["unit"] == unit][:12]}

    def _building(self) -> dict:
        """The manager sees hazards and device health. No occupancy, comfort or conversation."""
        h, wall = self.hub, self.clock.wall()
        units = []
        for uid in h.all_units():
            risk, status = h.risk(uid)
            nodes = [r for z, r in h.rooms.items() if z.startswith(uid + "/")]
            faults = [{"room": name, "sensor": d, "problem": p} for name, node in h.devices(uid).items() if node["node"] != "offline"
                      for d, p in node["sensors"].items() if p not in ("ok", "offline", "warming")]
            faults = [{"room": name, "sensor": None, "problem": "offline"} for name, n in h.devices(uid).items() if n["node"] == "offline"] + faults
            units.append({"id": uid, "faults": faults, "risk": risk, "status": status, "online": sum(h.online(r) for r in nodes), "nodes": len(nodes),
                          "locked": uid in h.units and h.units[uid].locked})
        return {"units": sorted(units, key=lambda x: -x["risk"] if x["risk"] > 20 else 0), "incidents": [i.view(wall) for i in h.incidents()],
                "history": [i.view(wall) for i in h.past if i.log[-1][1] != "raised" and i.hazard != "noise"][:20]}

    def series(self, unit: str, room: str, key: str, minutes: int) -> dict:
        r = self.hub.rooms[f"{unit}/{room}"]
        t, v = r.series(key, minutes * 60)
        k = max(1, len(t) // 120)
        pts = [[round(float(a)), round(float(b), 1)] for a, b in zip(t[::-1][::k][::-1], v[::-1][::k][::-1])]
        ahead = []
        if key == "co2" and r.twin and r.twin.now and pts:
            ahead = [[pts[-1][0] + m * 60, round(r.twin.forecast(m))] for m in range(0, 16)]
        return {"points": pts, "forecast": ahead}

    def lab(self) -> dict:
        zones = {}
        for i, (zid, r) in enumerate(self.hub.rooms.items()):
            truth = self.sim.b.get(zid)
            src = truth | self.hub.fresh(r) if zid in self.sim.skip else truth
            zones[zid] = {"co2": round(src["co2"]), "t": round(src["t"], 1), "co": round(src["co"]), "lpg": round(src["lpg"]),
                          "online": self.hub.online(r), "real": zid in self.sim.skip, "window": bool(self.sim.b.u["window"][i]),
                          "fan": bool(self.sim.b.u["fan"][i]), "ac": bool(self.sim.b.u["ac"][i])}
        ai = [s for s in self.copilot.stats if s["first_ok"] is not None]
        lat = sorted(s["seconds"] for s in self.copilot.stats if s["source"] != "rules")      # instant standard answers are not AI replies
        seen = self._building()
        return {"zones": zones, "scenes": {u: self.playing(u) for u in UNITS}, "live": {u: [k for k, need in scenes.NEEDS.items() if any(f"{u}/{r}" in self.sim.skip for r in need)] for u in UNITS},
                "auto": {u: self.auto.view(u) | {"t": round(self.hub.rooms[f"{u}/living"].last.get("t", 0))} for u in UNITS}, "units": seen["units"], "incidents": seen["incidents"], "people": {z.id: int(self.sim.b.u["people"][i]) for i, z in enumerate(ZONES)},
                "groq_online": self.groq.online, "groq_configured": self.groq.configured,
                "kpi": {"help_s": round(max(self.help_times), 1) if self.help_times else None,
                        "forecast_error": round(100 * sum(self.errors) / len(self.errors), 1) if len(self.errors) > 20 else None,
                        "schema_first": round(100 * sum(s["first_ok"] for s in ai) / len(ai)) if ai else None,
                        "answer_s": lat[len(lat) // 2] if lat else None, "replies": len(self.copilot.stats)}}

    @staticmethod
    def layout() -> dict:
        return {"height": HEIGHT, "units": UNITS, "corridors": CORRIDORS, "scenes": list(scenes.SCENES.values()),
                "zones": [{"id": z.id, "unit": z.unit, "room": z.room, "floor": z.floor, "x": z.x, "z": z.z, "w": z.w, "d": z.d} for z in ZONES]}
