"""Checks every AI reply passes before anyone sees it."""
import json
import re

from pydantic import ValidationError

from .schema import SEVERITY, Reply

_NATIVE = str.maketrans("०१२३४५६७८९೦೧೨೩೪೫೬೭೮೯", "01234567890123456789")
_NAMES = re.compile(r"PM\s?2\.5|PM\s?10|(?<![A-Za-z])CO\s?2|CO₂|ESP32", re.I)
_NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?")
_UNSAFE = re.compile(
    r"\b(ignore (the|this) alarm|false alarm|no need to (leave|worry|act)|(it is|it's|you are) (perfectly |completely )?safe to (stay|remain|continue)"
    r"|(do not|don't|no need to) (leave|evacuate)|silence the (alarm|buzzer)|safe (threshold|limit|level|range))\b", re.I)
_SWITCHING = re.compile(r"\b(turn|switch) (on|off)\b.{0,30}\b(fan|ac|air condition\w*|light|exhaust|switch|chimney|geyser)", re.I)
_NEGATED = re.compile(r"\b(do not|don't|never|avoid|without|not)\b[^.]{0,40}$", re.I)


_STUFFY = re.compile(r"\bstuffy\b|\b(poor|bad|little|low) (ventilation|airflow)|\b(lack of|not enough|little) (fresh )?air\b", re.I)
_NOT = re.compile(r"(\bnot?\b|n't\b|\bnever\b|\bwithout\b)[^.]{0,25}$", re.I)
WORDS, WORDS_ALARM = 28, 34
# Things no sensor can know. A responder must never be told the flat is empty on a guess.
_GUESS = re.compile(r"\b(occupants?|residents?|people|persons?|everyone|family|someone)\b[^.]{0,25}\b(evacuating|evacuated|leaving|left|escap\w+|unconscious|trapped|(is|are) (safe|out|outside|inside))\b"
                    r"|\b(services|responders|security|help|brigade|112|1906)\b[^.]{0,12}\b(has|have|had) been (called|contacted|alerted|notified|informed)", re.I)
_CO2 = re.compile(r"CO\s?2|CO₂|carbon dioxide", re.I)


def shorten(text: str, limit: int) -> str:
    """Whole sentences up to the limit. The actions carry the rest. Unchanged if even the first is too long."""
    kept = ""
    for part in re.split(r"(?<=[.!?।])\s+", text.strip()):
        if len(f"{kept} {part}".split()) > limit:
            break
        kept = f"{kept} {part}".strip()
    return kept if len(kept) >= 10 else text


def numbers(text: str) -> list[float]:
    text = _NAMES.sub(" ", text.translate(_NATIVE))
    return [float(n.replace(",", "")) for n in _NUM.findall(text)]


def grounded(reply: Reply, packet: dict) -> list[float]:
    """Numbers in the reply that are not in the packet. An empty list means it passes."""
    known = numbers(json.dumps(packet, ensure_ascii=False))
    said = numbers(" ".join((reply.explanation, reply.likely_cause, reply.emergency_summary)))
    return [n for n in said if not any(abs(abs(n) - abs(k)) < 1e-6 for k in known)]


def check(raw: str | dict, packet: dict) -> tuple[Reply | None, str]:
    """Returns (reply, "") or (None, reason)."""
    try:
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
        data = {k: v for k, v in data.items() if k in Reply.model_fields}
        if isinstance(data.get("actions"), list):
            data["actions"] = data["actions"][:3]                  # listed most important first
        if isinstance(data.get("confidence"), (int, float)) and 1 < data["confidence"] <= 100:
            data["confidence"] = data["confidence"] / 100          # 95 means 0.95
        reply = Reply.model_validate(data)
    except (ValueError, TypeError, ValidationError) as e:
        return None, f"schema: {type(e).__name__}"
    hazard = packet["minimum_severity"] in ("warning", "critical")
    reply.explanation = shorten(reply.explanation, WORDS_ALARM if hazard else WORDS)
    allowed = [a["id"] for a in packet["actions"]]
    if any(a not in allowed for a in reply.actions):
        return None, "action outside the tested list"
    if allowed and not reply.actions and packet["minimum_severity"] != "info":
        return None, "no action chosen"
    if bad := grounded(reply, packet):
        return None, "numbers not in telemetry: " + ", ".join(f"{b:g}" for b in bad[:4])
    text = f"{reply.explanation} {reply.emergency_summary}"
    if hazard and _UNSAFE.search(text):
        return None, "unsafe wording"
    if hazard and _GUESS.search(text):
        return None, "claims something no sensor can know"
    if len(reply.explanation.split()) > (WORDS_ALARM if hazard else WORDS):
        return None, "too long, use at most 20 words"
    if str(packet.get("trigger", "")).startswith("co_") and _CO2.search(f"{text} {reply.likely_cause}"):
        return None, "calls it CO2, but it is carbon monoxide (CO)"
    if str(packet.get("now", {}).get("air", "")).startswith("fresh") and any(not _NOT.search(text[: m.start()]) for m in _STUFFY.finditer(text)):
        return None, "calls the air stuffy, but it is fresh"
    if packet.get("switching_locked"):
        for m in _SWITCHING.finditer(text):
            if not _NEGATED.search(text[: m.start()]):
                return None, "suggests using a switch during a gas alarm"
    if SEVERITY.index(reply.severity) < SEVERITY.index(packet["minimum_severity"]):
        reply.severity = packet["minimum_severity"]      # rules set the floor, AI can only raise it
    if not hazard:
        reply.emergency_summary = ""
        if reply.severity == "critical":
            reply.severity = "warning"                   # only a real alarm may be called critical
    reply.actions = list(dict.fromkeys(reply.actions))[:3]
    return reply, ""
