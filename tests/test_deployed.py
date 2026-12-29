"""A real building runs with the simulator off. Views must work before and after nodes connect, and stay private."""
import json
import os
import subprocess
import sys

CODE = r"""
import asyncio, json
from nivas.runtime import Runtime
async def main():
    rt = Runtime()
    assert rt.sim is None
    for who in ("unit:101", "family:101", "manager"):
        json.dumps(rt.view(who))
    for _ in range(3):
        rt._ingest("nivas/101/living/telemetry", json.dumps({"t": 27, "rh": 55, "co2": 700, "pir": 1, "db": 40, "seq": 1, "hw": 1, "lv": {}}).encode())
        rt.hub.tick()
    flat = rt.view("unit:101")
    assert flat["rooms"]["living"]["real"] and flat["co2"] == 700 and flat["comfort"]
    manager = json.dumps(rt.view("manager"))
    assert not any(k in manager for k in ("occupancy", "co2", "comfort", "cards", "question"))
    await rt.http.aclose()
asyncio.run(main())
"""


def test_runs_without_the_simulator_and_manager_view_is_private(tmp_path):
    env = os.environ | {"NIVAS_DEMO": "0", "NIVAS_DATA": str(tmp_path), "GROQ_API_KEY": ""}
    r = subprocess.run([sys.executable, "-c", CODE], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1500:]
