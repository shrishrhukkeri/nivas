"""Lab scenes. Each is a switch, any mix can be on at once, and each flat has its own mix.

A scene only adds its own causes to the simulated flat: people, gas, heat or a broken
part. Nothing here touches the hub, so the hub has to work every mix out from its
sensors, as it would in a real building.
"""
from . import l0
from .layout import ROOMS

SCENES = {k: {"key": k, "icon": i, "title": t, "hint": h} for k, i, t, h in (
    ("guests", "users", "Guests arrive", "Five people. Fan on and AC lower."),
    ("heat", "sun", "Sunny afternoon", "32° and humid. NIVAS cools the room."),
    ("cooking", "chef", "Cooking dinner", "Heat, steam and a little gas."),
    ("lpg", "flame", "Gas leak", "The kitchen hose leaks. Switches lock."),
    ("co", "alert", "Geyser CO", "Bathroom door shut. Help is called at 60 s."),
    ("crash", "volume", "Loud crash", "Asks if you are OK. Turns off once answered."),
    ("offline", "wifi", "Node offline", "The living room node loses power."),
    ("unplug", "unplug", "Sensor removed", "The kitchen gas sensor is unplugged."),
    ("garbage", "activity", "Faulty sensor", "The living room air sensor sends garbage."),
    ("loose", "cable", "Loose wire", "Small jumps that only the AI notices."),
)}

# The nodes each scene plays with. A real node cannot be simulated, so its scenes are not offered in that flat.
NEEDS = {"guests": ("living",), "heat": ("living",), "cooking": ("kitchen",), "lpg": ("kitchen",), "co": ("bathroom",), "crash": ("living",),
         "offline": ("living",), "unplug": ("kitchen",), "garbage": ("living",), "loose": ("living",)}

# What each scene adds. Where two scenes touch the same thing, the larger value wins.
ADDS = {
    "guests": {("living", "people"): 5, ("living", "met"): 1.3},
    "heat": {("living", "people"): 2},
    "cooking": {("kitchen", "cook"): 1, ("kitchen", "people"): 1},
    "co": {("bathroom", "people"): 1, ("bathroom", "shower"): 1},
}
AIR, BREATH = {"guests", "heat", "cooking", "co"}, {"guests", "cooking"}      # scenes that change the air, and its CO₂
CLOSES_WINDOW = {"guests", "heat"}
# Gas: scene -> room, input, fast flow, seconds of it, then the flow that holds it well above the limit, and the level reached.
GAS = {"lpg": ("kitchen", "lpg", 16.0, 5.5, 0.12, 2700), "co": ("bathroom", "co", 0.8, 4.5, 0.003, 145)}
HOT_C, HOT_RH = 32.5, 0.72


def switch(s, unit: str, key: str, on: bool) -> bool:
    """Turn one scene on or off in one flat. Returns False if it already was."""
    active = s.scenes[unit]
    if (key in active) == on:
        return False
    if on and key in AIR and not active & AIR:            # the air before the first scene, so the Lab can put it back
        rooms = [s.index(unit, r) for r in ROOMS]
        s.before[unit] = s.t, {f: getattr(s.b, f)[rooms].copy() for f in ("t", "tm", "w", "co2", "voc")}
    active.add(key) if on else active.discard(key)
    for room, field in ADDS.get(key, {}):
        i = s.index(unit, room)
        values = [ADDS[k][room, field] for k in active if (room, field) in ADDS.get(k, {})]
        s.b.u[field][i] = max([s.base[field][i], *values])
    if key in CLOSES_WINDOW:
        i = s.index(unit, "living")
        if on:
            s.b.u["window"][i] = 0
        elif not active & CLOSES_WINDOW:                  # keep it open if someone opened it meanwhile
            s.b.u["window"][i] = max(s.b.u["window"][i], s.base["window"][i])
    if key in GAS:
        _gas(s, unit, key, on)
    if key == "co":
        s.b.set_door(f"{unit}/bedroom", f"{unit}/bathroom", not on)
    if key == "heat":
        _heat(s, unit, on)
    if key == "crash" and on:
        s.nodes[f"{unit}/living"].sound("impact", 104)
        s.nodes[f"{unit}/bedroom"].sound("impact", 98)    # next door, so it is still heard if the living room node is down
    living, kitchen = s.nodes[f"{unit}/living"], s.nodes[f"{unit}/kitchen"]
    living.online = "offline" not in active
    _break(living, "co2", "noisy" if "garbage" in active else "loose" if "loose" in active else None)
    _break(kitchen, "lpg", "missing" if "unplug" in active else None)
    return True


def undo(s, unit: str, key: str) -> None:
    """Take a finished scene back at once, instead of letting the air clear at its real pace. Only the Lab does this."""
    active, rooms = s.scenes[unit], [s.index(unit, r) for r in ROOMS]
    if key in GAS:
        gas = GAS[key][1]
        hall = f"C{unit[0]}/corridor"
        shared = any(key in s.scenes[u] for u in s.scenes if u[0] == unit[0])      # a neighbour's leak may still feed the corridor
        for zone in [f"{unit}/{r}" for r in ROOMS] + ([] if shared or hall not in s.nodes else [hall]):
            node = s.nodes[zone]
            i = s.index(*zone.split("/"))
            getattr(s.b, gas)[i] = s.b.u[f"{gas}_src"][i] = s.b.u[f"{gas}_vent"][i] = 0
            setattr(node, gas, l0.co_channel() if gas == "co" else l0.lpg_channel())
            node.sent[gas] = "ok"
    if key in AIR and unit in s.before:
        air = s.before[unit][1]
        back = (("co2", "voc") if not active & BREATH else ()) + (("t", "tm", "w") if not active & AIR else ())
        for f in back:
            getattr(s.b, f)[rooms] = air[f]


def clear(s, unit: str) -> None:
    """Everything off in this flat."""
    for key in list(s.scenes[unit]):
        switch(s, unit, key, False)


def _break(node, sensor: str, how: str | None) -> None:
    if how:
        node.broken[sensor] = how
    else:
        node.broken.pop(sensor, None)


def _gas(s, unit: str, key: str, on: bool) -> None:
    room, gas, fast, seconds, hold, level = GAS[key]
    i, turn = s.index(unit, room), s.turn()
    s.b.u[f"{gas}_src"][i] = fast if on else 0
    rooms = [s.index(unit, r) for r in ROOMS]
    s.b.u[f"{gas}_vent"][rooms] = 0 if on else 1          # fixed, then aired out, so the hub can see for itself that it is safe
    s.gas_turn[unit, key] = turn

    def settle(x):
        if x.gas_turn.get((unit, key)) == turn:           # ignore if it was switched again since
            x.b.u[f"{gas}_src"][i] = hold if on else 0
            x.b.u[f"{gas}_vent"][rooms] = 0
    s.schedule(seconds * max(0.0, 1 - getattr(s.b, gas)[i] / level) if on else 90, settle)


def _heat(s, unit: str, on: bool) -> None:
    from .sim.physics import sat_vapour
    b, living = s.b, s.index(unit, "living")
    rooms = [s.index(unit, r) for r in ("living", "bedroom", "kitchen")]
    free = not s.nodes[f"{unit}/living"].locked           # a gas alarm holds every switch, this one too
    if on:
        s.cool[unit] = {"air": [(i, b.t[i], b.tm[i], b.w[i]) for i in rooms], "on": {f: b.u[f][living] for f in ("ac", "fan")} if free else {}}
        for i in rooms:
            b.t[i] = b.tm[i] = HOT_C
            b.w[i] = HOT_RH * sat_vapour(HOT_C)
        if free:
            b.u["fan"][living] = b.u["ac"][living] = 0
            s.on_switch(unit)
    else:
        was = s.cool.pop(unit)
        for i, t, tm, w in was["air"]:
            b.t[i], b.tm[i], b.w[i] = t, tm, w

        def back_on(x):
            if x.nodes[f"{unit}/living"].locked:
                x.schedule(3, back_on)                    # wait until the gas alarm lets go
            elif "heat" not in x.scenes[unit]:
                for f, v in was["on"].items():
                    x.b.u[f][living] = max(x.b.u[f][living], v)
                x.on_switch(unit)
        back_on(s)
