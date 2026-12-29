"""HTTP and WebSocket API, and the web app. Run: python -m nivas"""
import hashlib
import hmac
import logging
import os
import secrets
from contextlib import asynccontextmanager

from fastapi import Body, Cookie, Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, text
from .layout import ROOMS, UNITS
from .runtime import Runtime
from .scenes import NEEDS, SCENES

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
rt: Runtime | None = None
ROLES = {f"unit:{u}" for u in UNITS} | {f"family:{u}" for u in UNITS} | {"manager"}


def _secret() -> bytes:
    config.DATA.mkdir(parents=True, exist_ok=True)
    f = config.DATA / "session.key"
    if not f.exists():
        f.write_bytes(secrets.token_bytes(32))
        f.chmod(0o600)
    return f.read_bytes()


SECRET = _secret()


def _codes() -> dict[str, str]:
    """NIVAS_ACCESS_CODES="101:abc,family-101:def,manager:ghi" -> {code: role}"""
    out = {}
    for part in filter(None, config.ACCESS_CODES.split(",")):
        name, _, code = part.strip().partition(":")
        role = name if name == "manager" else name.replace("-", ":") if name.startswith("family") else f"unit:{name}"
        if role in ROLES and len(code) >= 6:
            out[code] = role
    return out


CODES = _codes()


def sign(who: str) -> str:
    return f"{who}|{hmac.new(SECRET, who.encode(), hashlib.sha256).hexdigest()}"


def verify(token: str | None) -> str | None:
    who, _, _mac = (token or "").partition("|")
    return who if who in ROLES and hmac.compare_digest(sign(who), token or "") else None


def me(nivas: str | None = Cookie(None)) -> str:
    who = verify(nivas)
    if not who:
        raise HTTPException(401, "Please sign in")
    return who


def flat(who: str = Depends(me)) -> str:
    kind, _, unit = who.partition(":")
    if kind != "unit":
        raise HTTPException(403, "Only people in the flat can do this")
    return unit


def demo() -> None:
    if not config.DEMO:
        raise HTTPException(404)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global rt
    rt = Runtime()
    await rt.start()
    yield
    await rt.stop()


# Every action is async so it runs on the one loop that owns the hub. A plain def would run in another thread.
app = FastAPI(title="NIVAS", lifespan=lifespan, docs_url="/api/docs" if config.DEMO else None, redoc_url=None, openapi_url="/api/openapi.json" if config.DEMO else None)


@app.middleware("http")
async def headers(request, call_next):
    r = await call_next(request)
    r.headers["X-Content-Type-Options"] = "nosniff"
    r.headers["X-Frame-Options"] = "SAMEORIGIN"
    r.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api") or request.url.path in ("/", "/sw.js"):
        r.headers["Cache-Control"] = "no-store"
    return r


class SignIn(BaseModel):
    who: str = ""
    code: str = ""


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    room: str = "living"
    lang: str = "en"


class Control(BaseModel):
    fan: bool | None = None
    ac: bool | None = None
    set: int | None = Field(None, ge=22, le=28)


@app.get("/api/health")
async def health():
    return {"ok": True, "mqtt": rt.mqtt_ok, "local_ai": rt.local_ok, "groq": rt.groq.configured}


@app.get("/api/config")
async def configuration(nivas: str | None = Cookie(None)):
    return {"demo": config.DEMO, "who": verify(nivas), "layout": rt.layout(), "text": text.TEXT, "push_key": rt.push.public}


@app.post("/api/session")
async def sign_in(body: SignIn, response: Response):
    who = body.who if config.DEMO and body.who in ROLES else None
    for code, role in CODES.items():
        if hmac.compare_digest(code.encode(), body.code.encode()):
            who = role
    if not who:
        raise HTTPException(403, "That code did not work")
    response.set_cookie("nivas", sign(who), max_age=90 * 86400, httponly=True, samesite="strict", secure=not config.DEMO)
    return {"who": who}


@app.delete("/api/session")
async def sign_out(response: Response):
    response.delete_cookie("nivas")
    return {"ok": True}


@app.get("/api/series")
async def series(room: str = "living", key: str = "co2", minutes: int = 60, who: str = Depends(me)):
    unit = who.partition(":")[2]
    if not unit or room not in ROOMS or key not in ("co2", "t", "rh", "co", "lpg"):
        raise HTTPException(404)
    return rt.series(unit, room, key, max(5, min(minutes, 180)))


@app.post("/api/ask")
async def ask(body: Ask, unit: str = Depends(flat)):
    room = body.room if body.room in ("living", "bedroom") else "living"
    lang = body.lang if body.lang in text.LANGS else "en"
    busy = sum(c["thinking"] and c["unit"] == unit for c in rt.copilot.cards)
    if busy >= 2:
        raise HTTPException(429, "Still answering your last question")
    rt.spawn(rt.copilot.handle(unit, room, "question", question=body.question.strip(), lang=lang))
    return {"ok": True}


@app.post("/api/ok")
async def im_ok(unit: str = Depends(flat)):
    return {"ok": rt.hub.im_ok(unit), "rev": rt.pressed()}


@app.post("/api/control")
async def control(body: Control, unit: str = Depends(flat)):
    if not rt.control(unit, body.model_dump(exclude_none=True)):
        raise HTTPException(423, "Locked during a gas alarm" if rt.hub.units[unit].locked else "The living room node is offline")
    return {"ok": True, "rev": rt.pressed()}


@app.post("/api/action")
async def action(card: int = Body(), action: str = Body(), unit: str = Depends(flat)):
    c = next((c for c in rt.copilot.cards if c["id"] == card and c["unit"] == unit), None)
    if c is None or action not in c["params"]:
        raise HTTPException(404)
    if not rt.act(unit, c, action):
        raise HTTPException(423, "Locked during a gas alarm" if rt.hub.units[unit].locked else "The living room node is offline")
    c["done"] = [*c.get("done", []), action]
    return {"ok": True, "rev": rt.pressed()}


@app.post("/api/feel")
async def feel(vote: int = Body(embed=True, ge=-1, le=1), unit: str = Depends(flat)):
    """Too warm (+1) or too cool (-1) shifts this flat's comfort target a little."""
    u = rt.hub.units[unit]
    u.offset = 0.0 if vote == 0 else round(max(-1.0, min(1.0, u.offset + 0.25 * vote)), 2)
    return {"offset": u.offset, "rev": rt.pressed()}


@app.post("/api/auto")
async def automatic(on: bool = Body(embed=True), unit: str = Depends(flat)):
    rt.auto.enable(unit, on)
    return {"on": on, "rev": rt.pressed()}


@app.post("/api/privacy")
async def privacy(private: bool = Body(embed=True), unit: str = Depends(flat)):
    (rt.copilot.private.add if private else rt.copilot.private.discard)(unit)
    return {"private": private, "rev": rt.pressed()}


@app.post("/api/push")
async def subscribe(sub: dict = Body(), lang: str = Body("en"), who: str = Depends(me)):
    if not str(sub.get("endpoint", "")).startswith("https://") or not isinstance(sub.get("keys"), dict):
        raise HTTPException(422)
    rt.store.subscribe(who, lang if lang in text.LANGS else "en", sub)
    return {"ok": True}


@app.delete("/api/push", dependencies=[Depends(me)])
async def unsubscribe(endpoint: str = Body(embed=True)):
    rt.store.unsubscribe(endpoint)
    return {"ok": True}


@app.get("/api/lab", dependencies=[Depends(demo), Depends(me)])
async def lab():
    return rt.lab()


@app.post("/api/lab/scene", dependencies=[Depends(demo), Depends(me)])
async def run_scene(scene: str = Body(), unit: str = Body(), on: bool = Body(True)):
    """Each scene is a switch, and any mix can be on at once."""
    if scene not in SCENES or unit not in UNITS:
        raise HTTPException(404)
    if on and any(f"{unit}/{r}" in rt.sim.skip for r in NEEDS[scene]):
        raise HTTPException(409, "A real node runs this room")
    rt.scene(unit, scene, on)
    return {"ok": True, "scenes": rt.playing(unit), "rev": rt.pressed()}


@app.post("/api/lab/clear", dependencies=[Depends(demo), Depends(me)])
async def clear_scenes(unit: str = Body(embed=True)):
    if unit not in UNITS:
        raise HTTPException(404)
    rt.clear_scenes(unit)
    return {"ok": True, "scenes": rt.playing(unit), "rev": rt.pressed()}


@app.post("/api/lab/speed", dependencies=[Depends(demo), Depends(me)])
async def speed(speed: int = Body(embed=True, ge=1, le=60)):
    rt.clock.set_speed(speed)
    return {"ok": True}


@app.post("/api/lab/internet", dependencies=[Depends(demo), Depends(me)])
async def internet(online: bool = Body(embed=True)):
    rt.groq.online = online
    return {"ok": True}


@app.post("/api/lab/reset", dependencies=[Depends(demo), Depends(me)])
async def reset():
    rt.reset()
    return {"ok": True, "rev": rt.pressed()}


@app.websocket("/ws")
async def ws(socket: WebSocket):
    who = verify(socket.cookies.get("nivas"))
    origin = socket.headers.get("origin", "")
    if not who or (origin and origin.split("://")[-1] != socket.headers.get("host")):
        await socket.close(4401)
        return
    await socket.accept()
    rt.sockets[socket] = who
    try:
        await rt._to(socket, {"type": "state", "state": rt.view(who)})
        while True:
            await socket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        rt.sockets.pop(socket, None)


DIST, SITE = config.ROOT / "web" / "dist", "https://nivas.run.place"
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def page(path: str, request: Request):
    if path.startswith("api/"):
        raise HTTPException(404)
    f = (DIST / path).resolve()
    if path and f.is_relative_to(DIST) and f.is_file():
        return FileResponse(f)
    if not (DIST / "index.html").exists():
        return Response("Build the web app first: cd web && npm install && npm run build", 503)
    fresh, own = {"Cache-Control": "no-cache"}, os.getenv("RENDER_EXTERNAL_HOSTNAME")      # so an update is picked up at once
    if own and request.headers.get("host") == own:        # a link to Render's own address gets its preview from there too
        return Response((DIST / "index.html").read_text().replace(SITE, f"https://{own}"), media_type="text/html", headers=fresh)
    return FileResponse(DIST / "index.html", headers=fresh)
