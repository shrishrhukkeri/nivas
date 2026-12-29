"""Every action, through the real web server: signed in as a resident, their family and the manager."""
import json
import os
import socket
import subprocess
import sys
import time

import httpx
import pytest


def _free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def hub(tmp_path_factory):
    port, tmp = _free(), tmp_path_factory.mktemp("hub")
    env = os.environ | {"NIVAS_PORT": str(port), "MQTT_PORT": str(_free()), "NIVAS_DATA": str(tmp), "NIVAS_DEMO": "1", "GROQ_API_KEY": "", "OLLAMA_URL": "http://127.0.0.1:9"}
    with open(tmp / "log", "w") as log:
        p = subprocess.Popen([sys.executable, "-m", "nivas"], env=env, stdout=log, stderr=log)
        url = f"http://127.0.0.1:{port}"
        try:
            for _ in range(100):
                try:
                    if httpx.get(f"{url}/api/health").json()["mqtt"]:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            yield url, tmp / "log"
        finally:
            p.terminate()
            p.wait(10)


def _as(url: str, who: str) -> httpx.Client:
    c = httpx.Client(base_url=url, timeout=15)
    assert c.post("/api/session", json={"who": who}).status_code == 200
    return c


def test_every_action_answers(hub):
    url, log = hub
    home, family = _as(url, "unit:102"), _as(url, "family:102")
    assert httpx.get(f"{url}/api/series").status_code == 401
    for path, body, want in [
        ("control", {"fan": True}, 200), ("control", {"ac": True, "set": 26}, 200), ("control", {"set": 5}, 422), ("feel", {"vote": 1}, 200), ("privacy", {"private": True}, 200),
        ("ask", {"question": "Why is it stuffy?"}, 200), ("ok", {}, 200), ("push", {"sub": {"endpoint": "http://bad"}}, 422), ("action", {"card": 999, "action": "fan_on"}, 404),
        ("lab/speed", {"speed": 10}, 200), ("lab/speed", {"speed": 1}, 200), ("lab/internet", {"online": False}, 200), ("lab/internet", {"online": True}, 200), ("lab/scene", {"scene": "nope", "unit": "102"}, 404),
    ]:
        assert home.post(f"/api/{path}", json=body).status_code == want, path
    phone = {"endpoint": "https://push.example/abc", "keys": {"p256dh": "x", "auth": "y"}}
    assert home.post("/api/push", json={"sub": phone}).status_code == 200
    assert httpx.request("DELETE", f"{url}/api/push", json={"endpoint": phone["endpoint"]}).status_code == 401
    assert home.request("DELETE", "/api/push", json={"endpoint": phone["endpoint"]}).status_code == 200
    assert home.get("/api/lab").status_code == 200 and len(home.get("/api/series").json()["points"]) > 50
    for path, body in (("ask", {"question": "What are they doing?"}), ("ok", {}), ("control", {"fan": True})):
        assert family.post(f"/api/{path}", json=body).status_code == 403
    for scene in ("guests", "heat", "cooking", "lpg", "co", "crash", "unplug", "garbage", "loose", "offline"):
        r = home.post("/api/lab/scene", json={"scene": scene, "unit": "202", "on": True})
        assert r.status_code == 200 and scene in r.json()["scenes"], scene
    assert len(home.get("/api/lab").json()["scenes"]["202"]) == 10
    assert "lpg" not in home.post("/api/lab/scene", json={"scene": "lpg", "unit": "202", "on": False}).json()["scenes"]
    assert home.post("/api/lab/clear", json={"unit": "202"}).json()["scenes"] == [] and home.post("/api/lab/clear", json={"unit": "999"}).status_code == 404
    time.sleep(8)                                          # let the pattern models finish training, they once made reset slow
    t = time.time()
    assert home.post("/api/lab/reset", json={}).status_code == 200 and time.time() - t < 4
    assert "Traceback" not in log.read_text()


CO = r"""
import asyncio, json, time
from nivas import server
from nivas.runtime import Runtime
async def main():
    rt = server.rt = Runtime()
    got = []
    async def catch(ws, m): got.append((ws, m["alert"]["key"]))
    rt._to = catch
    rt.sockets.update({"mum": "family:101", "desk": "manager"})
    lv = LV
    for _ in range(4):
        rt.hub.ingest("nivas/101/bathroom/telemetry", json.dumps({"t": 27, "rh": 55, "co": 400, "seq": 1, "lv": lv}).encode())
        rt.hub.tick()
    inc = rt.hub.active["101", "co"]
    assert inc.stage == "escalated"
    from httpx import ASGITransport, AsyncClient
    async with AsyncClient(transport=ASGITransport(server.app), base_url="http://t") as c:
        c.cookies.set("nivas", server.sign("unit:101"))
        for _ in range(3):
            assert (await c.post("/api/ok")).status_code == 200
    await asyncio.sleep(0.05)
    assert got.count(("mum", "said_ok")) == 1 and got.count(("desk", "said_ok")) == 1, got
    v = rt.view("family:101")["incidents"][0]
    assert v["answered"] and v["stage"] == "escalated"      # help still comes
    await rt.http.aclose()
asyncio.run(main())
"""


@pytest.mark.parametrize("lv", [{"co": "critical"}, {}, {"co": "ok"}, {"co": 7}])      # the node's own flag may be missing or wrong
def test_a_late_ok_reaches_family_and_manager_once(tmp_path, lv):
    env = os.environ | {"NIVAS_DEMO": "0", "NIVAS_DATA": str(tmp_path), "GROQ_API_KEY": ""}
    r = subprocess.run([sys.executable, "-c", CO.replace("LV", repr(lv))], env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr[-1800:]


def test_a_press_shows_on_every_screen_at_once(hub):
    """The hub confirms a press straight away. It used to wait for the next one-second tick."""
    from websockets.sync.client import connect
    url, _ = hub
    home, family = _as(url, "unit:301"), _as(url, "family:301")
    screens = [connect(url.replace("http", "ws") + "/ws", additional_headers={"Cookie": f"nivas={c.cookies['nivas']}"}) for c in (home, family)]
    slow = []
    try:
        for i in range(12):
            on = i % 2 == 0
            at = time.perf_counter()
            rev = home.post("/api/control", json={"fan": on}).json()["rev"]
            for ws in screens:
                while True:
                    m = json.loads(ws.recv(timeout=5))
                    if m["type"] == "state" and m["state"]["rev"] >= rev:
                        break
                assert m["state"]["fan"] == int(on)
            slow.append(time.perf_counter() - at)
            time.sleep(0.13)
    finally:
        for ws in screens:
            ws.close()
    assert sorted(slow)[6] < 0.15, slow


def test_shared_links_have_a_preview(monkeypatch, tmp_path):
    """Chat apps read the preview from the address that was shared, so Render's own address must point at itself."""
    from fastapi.testclient import TestClient
    from nivas import server
    (tmp_path / "index.html").write_text((server.config.ROOT / "web" / "index.html").read_text())
    monkeypatch.setattr(server, "DIST", tmp_path)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME", "nivas-x.onrender.com")
    c = TestClient(server.app)
    own, main, odd = (c.get("/", headers={"host": h}).text for h in ("nivas-x.onrender.com", "nivas.run.place", "evil.example"))
    assert 'og:image" content="https://nivas-x.onrender.com/share.jpg"' in own and "run.place" not in own
    assert 'og:image" content="https://nivas.run.place/share.jpg"' in main and main == odd
    assert (server.config.ROOT / "web" / "public" / "share.jpg").stat().st_size < 300_000      # larger ones are dropped by some apps
