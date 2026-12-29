"""Building layout: 3 floors, 2 flats per floor, one corridor per floor. Metres."""
from dataclasses import dataclass

HEIGHT = 2.8
FLOORS = (1, 2, 3)
ROOMS = ("living", "bedroom", "kitchen", "bathroom")
# x, z, width, depth for flat A. Flat B is the mirror image across the corridor.
_PLAN = {
    "living": (3.0, 0.0, 5.0, 4.0),
    "kitchen": (0.0, 0.0, 3.0, 4.0),
    "bedroom": (3.0, 4.0, 5.0, 3.0),
    "bathroom": (0.0, 4.0, 3.0, 3.0),
}
_SPAN = 18.0  # 8 m flat + 2 m corridor + 8 m flat
DOORS = (("living", "kitchen"), ("living", "bedroom"), ("bedroom", "bathroom"))


@dataclass(frozen=True)
class Zone:
    unit: str
    room: str
    floor: int
    x: float
    z: float
    w: float
    d: float

    @property
    def id(self) -> str:
        return f"{self.unit}/{self.room}"

    @property
    def volume(self) -> float:
        return self.w * self.d * HEIGHT


def _build() -> list[Zone]:
    zones = []
    for f in FLOORS:
        for n, mirrored in ((1, False), (2, True)):
            for room in ROOMS:
                x, z, w, d = _PLAN[room]
                zones.append(Zone(f"{f}0{n}", room, f, _SPAN - x - w if mirrored else x, z, w, d))
        zones.append(Zone(f"C{f}", "corridor", f, 8.0, 0.0, 2.0, 7.0))
    return zones


ZONES = _build()
ZONE = {z.id: z for z in ZONES}
UNITS = [f"{f}0{n}" for f in FLOORS for n in (1, 2)]
CORRIDORS = [f"C{f}" for f in FLOORS]


def floor_of(unit: str) -> int:
    return int(unit[1]) if unit.startswith("C") else int(unit[0])


def neighbours(unit: str) -> list[str]:
    """Flats on the same floor, plus the flats directly above and below."""
    f = floor_of(unit)
    if unit.startswith("C"):
        return [u for u in UNITS if floor_of(u) == f]
    return [u for u in UNITS if u != unit and (floor_of(u) == f or (abs(floor_of(u) - f) == 1 and u[-1] == unit[-1]))]
