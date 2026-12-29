"""Straight answers to the everyday questions, worked out from the sensors before any model speaks.

A small model will happily explain why a fresh room is stuffy. So the hub decides the answer, and a model may
only say it better.
"""
import re

from .. import text
from ..hub import STUFFY_PPM, Hub
from ..l0 import CO_CLEAR, LPG_CLEAR

ASKS = {
    "power": r"power|energy|electric|\bbill\b|\bsave\b|बिजली|ವಿದ್ಯುತ್",
    "baby": r"baby|infant|newborn|toddler|बच्च|शिशु|ಮಗು",
    "gas": r"\bgas\b|\bleak|\blpg\b|carbon monoxide|\bco\b|गैस|ಅನಿಲ",
    "sensors": r"sensors?\b|everything (ok|okay|working|fine)|all (ok|okay|working)|सेंसर|ಸೆನ್ಸರ್",
    "stuffy": r"open.{0,14}window|stuffy|suffocat|fresh air|ventilat|air quality|घुटन|ताज़ी हवा|ಉಸಿರುಕಟ್ಟ|ತಾಜಾ ಗಾಳಿ",
}
HOT = r"temperature|comfortable|humid|\bhot\b|\bheat\b|\bcool\b|sweat|too (warm|humid)|गर्मी|उमस|ಸೆಕೆ|ಬಿಸಿ"
ASKS["hot"] = HOT                                  # last, so "is it too hot for a baby?" is about the baby
ASKS["air"] = r"\bair\b|co2|co₂|हवा|ಗಾಳಿ"
KINDS = {"stuffy": "stuffy", "humid_heat": "hot"}  # cards NIVAS raises by itself use the same answers
USEFUL = {"gas": (), "sensors": (), "air": ("open_window", "open_windows"), "hot": ("fan_on", "ac_on", "cool_down"), "stuffy": ("open_window", "open_windows"), "power": ("ac_save", "close_window"), "baby": ("open_window", "open_windows", "fan_on", "ac_on", "cool_down")}
NEARLY = 800


def intent(question: str) -> str:
    return next((k for k, words in ASKS.items() if re.search(words, question, re.I)), "")


def answer(hub: Hub, unit: str, room: str, asked: str, options: list[dict], lang: str = "en") -> tuple[str, list[str]] | None:
    """(the answer, the actions that belong to it), or None if a sensor it needs is missing."""
    r, u = hub.fresh(hub.rooms[f"{unit}/{room}"]), hub.units[unit]
    offer = {a["id"]: a for a in options if a["id"] in USEFUL[asked]}
    co2, t = r.get("co2"), r.get("t")
    say = lambda key, **kw: (text.say("answer", key, lang, **{"co2": f"{co2 or 0:.0f}", "t": f"{t or 0:.0f}"} | kw), list(offer))
    if asked == "gas":
        found = {}
        for name, key in (("kitchen", "lpg"), ("bathroom", "co")):
            zone = hub.rooms[f"{unit}/{name}"]
            v = hub.fresh(zone).get(key) if hub.online(zone) else None
            if v is None:
                return say("gas_blind", room=text.say("room", name, lang))       # never say "no leak" without a sensor to back it
            found[key] = v
        return say("gas_none" if found["lpg"] < LPG_CLEAR and found["co"] < CO_CLEAR else "gas_some", **{k: f"{v:.0f}" for k, v in found.items()})
    if asked == "sensors":
        bad = sum(1 for d in hub.devices(unit).values() if d["node"] == "offline" or any(s not in ("ok", "warming") for s in d["sensors"].values()))
        return say("sensors_bad" if bad else "sensors_ok", n=bad)
    if asked == "power":
        if "ac_save" in offer:
            return say("power_ac", **{k: offer["ac_save"][k] for k in ("set", "saving")})
        if "close_window" in offer:
            return say("power_window")
        if not u.ac["on"]:
            return say("power_off")
        return say("power_best", set=u.ac["set"]) if t is None or t <= u.ac["set"] + 2 else say("power_cooling", set=u.ac["set"])
    if asked == "hot":
        if t is None or "rh" not in r:
            return None
        warm = hub.comfort(unit, room)["vote"] > 0.5
        if warm and unit in hub.easing and u.ac["on"]:
            return say("hot_easing", rh=f"{r['rh']:.0f}", set=u.ac["set"])
        return say("hot_yes" if warm else "hot_no", rh=f"{r['rh']:.0f}", set=u.ac["set"]) if warm or not (u.ac["on"] and t > u.ac["set"] + 2) else say("power_cooling", set=u.ac["set"])
    if co2 is None:
        return None
    if asked == "air" and co2 < NEARLY:
        return say("air_good")
    if asked in ("stuffy", "air"):
        return say("stuffy_yes" if co2 >= STUFFY_PPM else "stuffy_soon" if co2 >= NEARLY else "stuffy_no")
    if t is None:
        return None
    return say("baby_air" if co2 >= STUFFY_PPM else "baby_warm" if t > 27 else "baby_cool" if t < 20 else "baby_good")
