"""50 situations through the copilot with the local model only: is each reply valid, true to the sensors and on topic?

    LOCAL_MODEL=qwen3.5:2b uv run python evals/copilot.py [out.json]

"On topic" is a checklist, not a person's score: each situation lists what a useful reply must mention or suggest.
"""
import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from nivas import config, scenes  # noqa: E402
from nivas.ai import story  # noqa: E402
from nivas.ai.copilot import BASE, Copilot  # noqa: E402
from nivas.ai.guards import check, grounded  # noqa: E402
from nivas.ai.llm import LLMError, Ollama, compact  # noqa: E402
from nivas.ai.schema import Reply, reply_schema  # noqa: E402
from nivas.clock import ManualClock  # noqa: E402
from nivas.hub import Hub  # noqa: E402
from nivas.sim.nodes import Simulator  # noqa: E402

AIR, HEAT, GAS, CO = r"co2|air|window|ventil|fresh|stuffy", r"warm|hot|heat|cool|humid|fan|\bac\b|°|temperature", r"gas|lpg|leak|cylinder|valve", r"carbon monoxide|\bco\b|geyser"
# scenes on, seconds, room, kind, question, what a useful answer must mention or suggest
CASES = [
    *[((f, s), t, r, k, "", w) for f in ("101", "202", "301") for s, t, r, k, w in (
        ("lpg", 60, "kitchen", "lpg_critical", GAS), ("co", 60, "bathroom", "co_critical", CO), ("guests", 4000, "living", "stuffy", AIR),
        ("heat", 400, "living", "humid_heat", HEAT), ("offline", 60, "living", "node_down", r"node|power|wi-?fi|sensor"), ("unplug", 60, "kitchen", "fault_missing:gas", r"sensor|gas"),
        ("garbage", 120, "living", "fault_erratic:air", r"sensor|reading|air"), ("crash", 5, "living", "noise_warning", r"loud|sound|noise|ok|crash"))],
    *[((f, s), t, "living", "question", q, w) for f, s, t, q, w in (
        ("101", "", 200, "Why is it stuffy?", AIR), ("101", "guests", 4000, "Why is it stuffy?", AIR), ("101", "", 200, "Can I save power?", r"ac|fan|power|energy|sav"),
        ("202", "", 200, "Can I save power?", r"ac|fan|power|energy|sav"), ("301", "", 200, "Is it OK for a baby?", r"yes|warm|cool|comfort|fresh"),
        ("101", "heat", 300, "Is it OK for a baby?", r"warm|hot|cool"), ("101", "guests", 4000, "Is it OK for a baby?", AIR),
        ("101", "", 200, "Should I open a window?", AIR), ("102", "", 200, "Is the air clean right now?", AIR), ("201", "guests", 4000, "What should I do about the air?", AIR),
        ("101", "heat", 300, "How do I cool this room?", HEAT), ("202", "heat", 300, "Why do I feel so hot?", HEAT), ("301", "", 200, "What is the temperature?", HEAT),
        ("101", "", 200, "Is it too humid?", HEAT), ("101", "cooking", 900, "Is it safe to keep cooking?", r"gas|air|cook|window|safe|ventil"),
        ("302", "", 200, "Will it get stuffy tonight?", AIR), ("101", "guests", 4000, "Do we need fresh air?", AIR), ("201", "", 200, "Is there any gas leak?", GAS),
        ("101", "lpg", 60, "Can I turn on the fan?", r"switch|leave|valve|gas"), ("101", "co", 60, "What is that beeping?", CO),
        ("102", "", 200, "Is my room comfortable?", HEAT + "|comfort"), ("302", "heat", 300, "Is it too hot to sleep?", HEAT + "|sleep"),
        ("101", "", 200, "What is the CO2 level?", AIR), ("202", "guests", 4000, "We have many guests. Any advice?", AIR + "|" + HEAT),
        ("301", "", 200, "How is the air at home?", AIR), ("101", "unplug", 60, "Is everything working?", r"sensor|working|air|fresh"))],
]


def situation(unit: str, scene: str, seconds: int, seed: int):
    ck, box = ManualClock(), {}
    hub = Hub(ck, lambda t, p: box["s"].command(t, p))
    box["s"] = sim = Simulator(hub.ingest, seed=seed)
    def switched(u):                              # the scene used the AC switch, and the hub knows it
        i = sim.index(u, "living")
        hub.units[u].fan, hub.units[u].ac["on"] = int(sim.b.u["fan"][i]), int(sim.b.u["ac"][i])
    sim.on_switch = switched
    urgent = scene in ("lpg", "co", "crash", "unplug", "garbage", "offline")
    step, t, began = 1 if urgent else 5, 0, False
    while t < 120 + seconds:
        if t >= 120 and scene and not began:
            began = scenes.switch(sim, unit, scene, True)
        t += step
        ck.advance(step), sim.advance(step), sim.poll(ck.sim(), True), hub.tick()
        if t > 150 and scene in ("lpg", "co", "crash") and hub.incidents(unit):
            break
        if scene == "guests" and hub.rooms[f"{unit}/living"].last.get("co2", 0) > 1080:
            break
    return hub


class NoCloud:
    configured = online = False

    async def ask(self, *a, **k):
        raise LLMError("groq: offline")


async def main() -> None:
    rows = []
    async with httpx.AsyncClient() as http:
        for n, ((unit, scene), seconds, room, kind, question, want) in enumerate(CASES):
            hub = situation(unit, scene, seconds, n)
            inc = next(iter(hub.incidents(unit)), None)
            bot = Copilot(hub, NoCloud(), Ollama(http), lambda c: None)
            card = await bot.handle(unit, room, kind, inc if kind.endswith("critical") or kind.startswith("noise") else None, question)
            stat, reply = bot.stats[-1], card["reply"]
            packet = story.packet(hub, unit, room, kind.partition(":")[0], inc if kind.endswith("critical") or kind.startswith("noise") else None, question, "English", kind.partition(":")[2])
            offered = {a["id"] for a in packet["actions"]}
            said = " ".join([reply["explanation"], reply["likely_cause"], *reply["actions"]]).replace("_", " ")
            full = Reply.model_validate(reply)
            # The same facts put straight to the model, once, whatever the app would have shown
            try:
                raw = await Ollama(http).ask(BASE, compact(packet), reply_schema([a["id"] for a in packet["actions"]]))
                ok, why = check(raw, packet)
            except LLMError as e:
                raw, ok, why = "", None, str(e)
            rows.append({"model_valid_json": bool(raw) and not why.startswith("schema"), "model_passed_guards": ok is not None, "guard": why, "flat": unit, "scene": scene, "kind": kind, "question": question, "source": card["source"], "asked_model": stat["tries"] > 0, "first_schema_ok": stat["first_ok"],
                         "first_try_accepted": stat["tries"] == 1 and card["source"] == "local", "rejected": stat["rejected"], "seconds": stat["seconds"],
                         "final_valid": set(reply["actions"]) <= offered, "grounded": not grounded(full, packet) or card["source"] != "local",
                         "words": len(reply["explanation"].split()), "on_topic": bool(re.search(want, said, re.I)), "explanation": reply["explanation"], "actions": reply["actions"]})
            print(n, unit, scene, kind, "|", question, "|", card["source"], stat["rejected"], "|", reply["explanation"][:150], reply["actions"], flush=True)
    times, n = sorted(r["seconds"] for r in rows if r["asked_model"]), len(rows)
    out = {"model": config.LOCAL_MODEL, "situations": n, "model_valid_json_first_time": sum(r["model_valid_json"] for r in rows), "model_passed_guards_first_time": sum(r["model_passed_guards"] for r in rows),
           "valid_reply_shown": sum(r["final_valid"] for r in rows), "true_to_sensors": sum(r["grounded"] for r in rows), "on_topic": sum(r["on_topic"] for r in rows),
           "longest_reply_words": max(r["words"] for r in rows), "shown_from": dict(Counter(r["source"] for r in rows)), "median_model_seconds": times[len(times) // 2] if times else None}
    print(json.dumps(out, indent=1))
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(out | {"rows": rows}, indent=1, ensure_ascii=False))


asyncio.run(main())
