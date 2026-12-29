"""What the AI is never allowed to say, whichever model wrote it."""
import json

import pytest

from nivas.ai.guards import check

PACKET = {"minimum_severity": "critical", "now": {"lpg_ppm": 2579}, "actions": [{"id": a} for a in ("no_switches", "close_valve", "open_windows", "leave_home")],
          "switching_locked": True}
GOOD = {"severity": "critical", "explanation": "LPG is at 2579 ppm. Leave now.", "likely_cause": "A leaking hose", "actions": ["no_switches", "leave_home"],
        "emergency_summary": "LPG leak in the kitchen.", "confidence": 0.9}


def test_a_good_reply_passes():
    assert check(GOOD, PACKET)[0]


@pytest.mark.parametrize("change", [
    {"explanation": "LPG is at 9000 ppm."}, {"explanation": "This is above the safe threshold of 2579 ppm."}, {"explanation": "This is a false alarm."},
    {"explanation": "Turn on the exhaust fan."}, {"explanation": "It is safe to stay inside."}, {"actions": ["call_mum"]}, {"actions": []}, {"severity": "fine"},
])
def test_bad_replies_are_blocked(change):
    assert check(GOOD | change, PACKET)[0] is None


def test_harmless_slips_are_repaired_and_severity_cannot_drop():
    r, _ = check(json.dumps(GOOD | {"actions": ["no_switches", "close_valve", "open_windows", "leave_home"], "confidence": 95, "severity": "info"}), PACKET)
    assert r.actions == ["no_switches", "close_valve", "open_windows"] and r.confidence == 0.95 and r.severity == "critical"


def test_garbage_is_not_a_reply():
    assert check("not json", PACKET)[0] is None


# ---- everyday answers: the hub decides, the model may only say it better -----------------------------
def fresh_flat(co2, t=25, ac=1, setpoint=24):
    from nivas.clock import ManualClock
    from nivas.hub import Hub
    ck = ManualClock()
    hub = Hub(ck, lambda t, p: None)
    hub.units["101"].ac = {"on": ac, "set": setpoint}
    for i in range(200):
        ck.advance(1)
        hub.ingest("nivas/101/living/telemetry", json.dumps({"t": t, "rh": 50, "co2": co2 + i % 5, "pir": 1, "db": 40 + i % 3, "seq": i, "hw": 1}).encode())
        hub.tick()
    return hub


def ask(hub, question, lang="en"):
    import asyncio
    from types import SimpleNamespace

    from nivas.ai.copilot import Copilot
    ollama = SimpleNamespace(ready=lambda: asyncio.sleep(0, False))
    return asyncio.run(Copilot(hub, SimpleNamespace(configured=False, online=False), ollama, lambda c: None).handle("101", "living", "question", None, question, lang))


@pytest.mark.parametrize("question, co2, t, says, actions", [
    ("Why is it stuffy?", 568, 25, "It isn't stuffy", []),
    ("Why is it stuffy?", 1400, 25, "over the 1,000 limit", ["open_window"]),
    ("Can I save power?", 568, 24, "less", ["ac_save"]),
    ("Is it OK for a baby?", 568, 25, "Yes, the room is comfortable", []),
    ("Is it OK for a baby?", 568, 31, "A little warm at 31°", None),
])
def test_everyday_questions_get_a_short_true_answer(question, co2, t, says, actions):
    card = ask(fresh_flat(co2, t), question)
    text = card["reply"]["explanation"]
    assert says in text and len(text.split()) <= 20 and card["source"] == "sensors", text
    assert actions is None or card["reply"]["actions"] == actions, card["reply"]["actions"]
    for lang in ("hi", "kn"):
        assert "{" not in ask(fresh_flat(co2, t), question, lang)["reply"]["explanation"]


def test_a_model_cannot_ramble_or_call_fresh_air_stuffy():
    p = {"minimum_severity": "info", "now": {"co2_ppm": 568, "air": "fresh, not stuffy"}, "actions": [{"id": "all_good"}]}
    say = lambda x: check(GOOD | {"severity": "info", "actions": [], "explanation": x}, p)
    assert say("The room feels stuffy because CO2 is 568 ppm.")[0] is None
    assert say("CO2 is fine because " + "people breathe and talk in rooms and " * 5 + "so on.")[1].startswith("too long")
    assert len(say("CO2 is fine today. " + "This happens when people breathe and talk in rooms. " * 4)[0].explanation.split()) <= 28      # whole sentences only
    assert say("It isn't stuffy. CO2 is 568 ppm.")[0]


def test_carbon_monoxide_is_never_called_co2():
    p = PACKET | {"trigger": "co_critical", "now": {"co_ppm": 145}, "switching_locked": False}
    assert check(GOOD | {"explanation": "CO2 is at 145 ppm. Leave now."}, p)[0] is None
    assert check(GOOD | {"explanation": "Carbon monoxide is at 145 ppm. Leave now."}, p)[0]


def test_a_responder_is_never_told_a_guess_about_people():
    for claim in ("LPG leak in the kitchen, occupants evacuating.", "Gas leak. All residents have left the flat.", "Gas leak. Emergency services have been contacted."):
        assert check(GOOD | {"emergency_summary": claim}, PACKET)[1] == "claims something no sensor can know", claim
    assert check(GOOD | {"emergency_summary": "Cooking gas leak in the kitchen. Take everyone outside."}, PACKET)[0]
