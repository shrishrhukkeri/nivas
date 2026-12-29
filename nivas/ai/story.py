"""Sensor story: the short, anonymous packet a model sees, with actions already tested on the twin."""
from .. import comfort
from ..health import SAFETY
from ..hub import STUFFY_PPM, Hub, Incident

ROOM = {"living": "living room", "bedroom": "bedroom", "kitchen": "kitchen", "bathroom": "bathroom", "corridor": "corridor"}
FLOOR = {"stuffy": "advisory", "humid_heat": "advisory", "unusual": "advisory",
         "noise_warning": "warning", "co_warning": "warning", "lpg_warning": "warning",
         "co_critical": "critical", "lpg_critical": "critical"}
HINT = {
    "stuffy": "people breathing, or cooking fumes, in a room with little fresh air",
    "humid_heat": "warm, humid air with little air movement",
    "unusual": "a pattern this room does not normally show",
    "noise_warning": "a very loud sound nearby",
    "co_warning": "carbon monoxide building up slowly, often from a gas geyser or stove with poor airflow",
    "co_critical": "carbon monoxide from a gas geyser or stove in a closed room",
    "lpg_warning": "LPG rising with no sign of cooking, so probably a leak",
    "lpg_critical": "a cooking gas leak from the cylinder, hose or stove",
}


FAULT = {"missing": "no signal at all, so it may be unplugged or without power", "erratic": "values jump about or are physically impossible",
         "frozen": "the same value repeats, which a working sensor never does", "wrong": "it disagrees strongly with the other rooms",
         "suspect": "the signal is less steady than this sensor's normal, often a loose wire"}
SENSOR = {"climate": "temperature and humidity sensor", "air": "air quality sensor", "gas": "LPG gas sensor", "co": "carbon monoxide sensor",
          "presence": "presence sensor", "sound": "sound level sensor"}


def is_fault(kind: str) -> bool:
    return kind.startswith("fault_") or kind in ("node_down", "flat_down")


def protects(hub: Hub, unit: str, room: str, kind: str, device: str) -> bool:
    """Does this fault weaken gas or CO protection?"""
    h = hub.rooms[f"{unit}/{room}"].health
    return kind == "flat_down" or (bool(SAFETY & set(h.devices())) if kind == "node_down" else device in SAFETY and kind != "fault_suspect")


def actions(hub: Hub, unit: str, room: str, kind: str, device: str = "") -> list[dict]:
    """Every option is checked here first. The model can only pick from this list."""
    live = {i.hazard for i in hub.danger(unit)}
    if not is_fault(kind) and kind != "noise_warning" and live:
        kind = "lpg_critical" if "lpg" in live else "co_critical"       # danger first, whatever was asked
        if live == {"lpg", "co"}:                         # no switch may be touched, so not the geyser's either
            return [{"id": "no_switches"}, {"id": "leave_home"}, {"id": "open_windows"}, {"id": "call_112"}]
    if kind.startswith("lpg"):
        return [{"id": "no_switches"}, {"id": "close_valve"}, {"id": "open_windows"}, {"id": "leave_home"}, {"id": "call_1906"}]
    if kind.startswith("co_"):
        return [{"id": "leave_room"}, {"id": "open_windows"}, {"id": "appliance_off"}, {"id": "call_112"}]
    if kind == "noise_warning":
        return [{"id": "confirm_ok"}, {"id": "call_112"}]
    if is_fault(kind):
        fix = {"id": "check_sensor" if kind.startswith("fault_") else "check_node"}
        return [fix, {"id": "pause_gas"}] if protects(hub, unit, room, kind, device) else [fix]
    if unit not in hub.units:
        return []
    u, r = hub.units[unit], hub.rooms[f"{unit}/{room}"]
    if r.twin is None:
        room, r = "living", hub.rooms[f"{unit}/living"]
    out, last, now = [], hub.fresh(r), hub.comfort(unit, room)
    co2, window = last.get("co2", 0), r.twin.window > 0
    ac = bool(u.ac["on"])
    if (co2 > 800 and not window or co2 >= STUFFY_PPM) and hub.outdoor["pm"] < 90:      # still stuffy: open it wider, whatever the twin thinks
        a = {"id": "open_window", "manual": True}
        m = r.twin.minutes_to(min(1000.0, co2 * 0.8), window=1)
        after = r.twin.forecast(15, window=1)
        if m is not None and after is not None:
            a |= {"minutes": max(1, m), "target": round(min(1000.0, co2 * 0.8)), "co2_after": round(after, -1)}
            out.append({k: int(v) if isinstance(v, float) else v for k, v in a.items()})
        elif co2 >= STUFFY_PPM:
            out.append({"id": "open_windows", "manual": True})      # no honest estimate of the time, but still the right thing to do
    if window and ac and co2 < 800:
        out.append({"id": "close_window", "manual": True})
    if not hub.comfort_known(unit, room):
        now = {"vote": 0.4, "label": "comfortable"}       # temperature unknown, so no heating or cooling advice
    if now["vote"] > 0.5:
        if not u.fan and last.get("t", 30) < 35:
            v = hub.comfort(unit, room, fan=True)
            if v["vote"] < now["vote"] - 0.1:
                out.append({"id": "fan_on", "comfort_after": v["label"]})
        if not ac:
            for sp in (28, 27, 26, 25, 24):              # highest setting that is still comfortable
                if comfort.assess(sp, 55, ac=True, fan=bool(u.fan), outdoor_mean=hub.outdoor["mean"], offset=u.offset)["vote"] <= 0.5:
                    out.append({"id": "ac_on", "set": sp})
                    break
    if ac and now["vote"] < 0.3 and u.ac["set"] < 27:
        for sp in (28, 27, 26, 25):
            if sp > u.ac["set"] and comfort.assess(sp, 55, ac=True, fan=True, outdoor_mean=hub.outdoor["mean"], offset=u.offset)["vote"] <= 0.5:
                out.append({"id": "ac_save", "set": sp, "saving": 6 * (sp - u.ac["set"])})
                break
    if not out:
        out.append({"id": "all_good"})
    if not hub.can_switch(unit):
        out = [a for a in out if a["id"] not in ("fan_on", "ac_on", "ac_save")]
    if kind in RELEVANT:                                 # a card about stuffy air is no place for power tips
        out = [a for a in out if a["id"] in RELEVANT[kind]] or [{"id": "cool_down", "manual": True} if kind == "humid_heat" else {"id": "all_good"}]
    return out[:4]


RELEVANT = {"stuffy": ("open_window", "open_windows"), "humid_heat": ("fan_on", "ac_on", "cool_down")}


EFFECT = {
    "open_window": "CO2 falls to {target} ppm in about {minutes} minutes",
    "close_window": "keeps cooled air inside",
    "fan_on": "room should feel {comfort_after}",
    "ac_on": "set to {set} C, the highest setting that is still comfortable",
    "ac_save": "set to {set} C with the fan on, about {saving}% less AC energy",
    "cool_down": "drink water, wear light clothes, damp cloth on skin",
    "all_good": "nothing needs to change",
    "no_switches": "do not touch any switch, flame or phone near the leak",
    "close_valve": "close the cylinder valve if it is safe to reach",
    "open_windows": "open doors and windows by hand",
    "leave_home": "take everyone outside",
    "call_1906": "LPG emergency helpline 1906, from outside",
    "leave_room": "get into fresh air now",
    "appliance_off": "stop the geyser or stove only if you can do it on the way out",
    "call_112": "emergency number 112",
    "confirm_ok": "press I'm OK so nobody is called",
    "check_sensor": "check the sensor's plug, wiring and power",
    "check_node": "check the node's power and the Wi-Fi",
    "pause_gas": "avoid gas appliances in this room until the fault is fixed",
}


def packet(hub: Hub, unit: str, room: str, kind: str, inc: Incident | None = None,
           question: str = "", language: str = "English", device: str = "") -> dict:
    r = hub.rooms[f"{unit}/{room}"]
    now, trends, outlook = {}, [], []
    last = hub.fresh(r)
    for key, name, digits in (("co2", "co2_ppm", 0), ("t", "temperature_c", 1), ("rh", "humidity_pct", 0), ("co", "co_ppm", 0), ("lpg", "lpg_ppm", 0)):
        if key in last:
            now[name] = round(last[key], digits) if digits else round(last[key])
    span = 30
    names = {"co2": ("CO2", "ppm", 100), "t": ("Temperature", "C", 1), "rh": ("Humidity", "%", 6), "co": ("CO", "ppm", 10), "lpg": ("LPG", "ppm", 150)}
    if kind.startswith(("co_", "lpg")):
        span = 5
    for key, (name, unit_name, least) in names.items():
        if key in last:
            d = r.change(key, span * 60)
            if abs(d) >= least:
                d = round(abs(d), 1) if key == "t" else round(abs(d))
                sign = "rose" if r.change(key, span * 60) > 0 else "fell"
                trends.append(f"{name} {sign} by {d} {unit_name} in the last {span} minutes")
    if unit in hub.units and room in ("living", "bedroom"):
        u, c = hub.units[unit], hub.comfort(unit, room)
        if hub.comfort_known(unit, room):
            now |= {"comfort": c["label"], "feels_like_c": c["feels"]}
        now |= {"people_at_home": hub.occupancy(unit),
                "window": "unknown" if "co2" not in last else "probably open" if r.twin.window else "probably closed", "fan": "on" if u.fan else "off",
                "ac": f"on at {u.ac['set']} C" if u.ac["on"] else "off"}
        f = r.twin.forecast(15) if "co2" in last else None
        if f is not None and not is_fault(kind):
            outlook.append(f"CO2 will be about {int(round(f, -1))} ppm in 15 minutes if nothing changes" if abs(f - last["co2"]) >= 60 else "CO2 is steady")
        if "co2" in last:                                # said outright, because a small model misjudges the number
            now["air"] = "stuffy" if last["co2"] >= 1000 else "getting stuffy" if last["co2"] >= 800 else "fresh, not stuffy"
    opts = [{"id": a["id"], "effect": EFFECT[a["id"]].format(**a)} for a in actions(hub, unit, room, kind, device)]
    p = {"trigger": kind, "room": ROOM[room], "minimum_severity": FLOOR.get(kind, "info"), "now": now, "trends": trends,
         "outlook": outlook,
         "actions": opts, "language": language}
    if not is_fault(kind) and not inc:                  # comfort facts only confuse a small model during an alarm
        p |= {"good_co2_ppm": 1000, "outdoor": {"temperature_c": hub.outdoor["t"], "pm25": hub.outdoor["pm"]}}
    if is_fault(kind):
        p["now"] = {}                                   # room values are not evidence about a broken sensor
        p["minimum_severity"] = "warning" if protects(hub, unit, room, kind, device) else "advisory"
        p["trends"], p["outlook"] = [], []
        if kind.startswith("fault_"):
            p["faulty_sensor"] = SENSOR[device]
            p["fault_seen"] = FAULT[kind[6:]]
            if device not in SAFETY:
                p["handling"] = "its readings are still watched" if kind == "fault_suspect" else "its readings are no longer used for comfort advice"
        else:
            p["fault_seen"] = "every node in the flat went silent" if kind == "flat_down" else "this room's node went silent"
        if p["minimum_severity"] == "warning":
            p["protection"] = "gas protection in this room is reduced until this is fixed, but any alarm must still be treated as real"
    if kind in HINT:
        p["probable_cause"] = HINT[kind]
    if inc:
        p["alarm"] = {"level": inc.level, "highest_ppm" if inc.hazard != "noise" else "loudest_db": round(inc.peak),
                      "status": {"alert": "waiting for the occupant to answer", "paused": "occupant answered",
                                 "escalated": "help has been called", "resolved": "over"}[inc.stage]}
        p["switching_locked"] = inc.hazard == "lpg"
        if inc.hazard == "noise" and hub.units[unit].sounds:
            p["alarm"]["sounds_like"] = hub.units[unit].sounds[-1][1]["label"]
    if kind == "noise_warning":
        p["now"], p["trends"], p["outlook"] = {}, [], []     # the air has nothing to do with a loud sound
    others = [i for i in hub.danger(unit) if i is not inc]
    if others and not is_fault(kind):
        i = others[0]
        p["live_alarm"] = {"kind": f"{i.hazard}_critical", "what": "cooking gas leak" if i.hazard == "lpg" else "carbon monoxide", "room": ROOM[i.room], "ppm": round(i.value)}
        p["minimum_severity"] = "critical"
        p["outlook"] = []
    if question:
        p["question"] = question[:300]
    return p
