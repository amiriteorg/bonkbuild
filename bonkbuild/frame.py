"""Frames no shop sells: a printed guard frame, worked out from the propeller, the motor and the board it has to carry.

Four thin hoops round the props, touching or a little apart. Three ribs carry each motor. The star between the hoops
holds the board on four posts and the battery on a strap. Everything stands on one flat face, so it prints without support.

The numbers here are enough to weigh it and to compare it with bought frames. design/guard.py draws the same numbers as a solid.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from math import acos, degrees, hypot, pi, sqrt

from .schemas import Part

PAGE = "https://github.com/amiriteorg/bonkbuild/blob/main/docs/FRAME.md"
WALL = 1.0  # two wide lines of a 0.4 mm nozzle. At 0.8 a hoop cracked below walking speed with the bigger pack
TIP = 1.7  # air between blade tip and hoop
LOW, HIGH = -1.0, 13.0  # bottom of the floor and top of the hoops; the motor stands on z = 1
FLOOR = 2.0
WIDER = (0, 3, 6)  # spacings the solver may choose from
RIB_W, RIB_H, RIBS = 2.0, 4.0, 3
CAN = 8.0  # ribs keep this far from the motor's axis above the floor, so the can turns freely
WINDOWS, WINDOW = 10, 6.0  # diamonds cut from each hoop, on their point so they print. 8 mm ones made PrusaSlicer ask for supports
POST_R, SCREW = 2.1, 1.6  # M2 screws cut their own thread
BOARD = 25.5  # hole spacing it is drawn for
SLOT_L, SLOT_W, PACKS = 9.0, 2.0, (18.0, 15.5)  # strap slots, and the pack widths they are cut for, widest that fits first
DENSITY = 1.27e-3  # g/mm3, PETG
USD_PER_KG = 25.0
WASTE = 1.3  # skirt, first tries


@dataclass(frozen=True)
class Frame:
    prop_mm: float
    mount: str  # like 4xM2@9
    wider: float = 0.0  # mm between neighbouring hoops. More air past board and battery, more size and weight

    @property
    def inner(self) -> float:
        return self.prop_mm / 2 + TIP

    @property
    def outer(self) -> float:
        return self.inner + WALL

    @property
    def post(self) -> float:
        """The board sits turned by 45 degrees, so its holes are on the axes."""
        return BOARD / sqrt(2)

    @property
    def a(self) -> float:
        """Half the distance between neighbouring motors: as close as hoops and screw posts allow."""
        a, need = self.outer - WALL / 2, self.inner + SCREW / 2 + 1.1
        while hypot(self.post - a, a) < need:
            a += 0.05
        return round(a + self.wider / 2, 2)

    @property
    def screws(self) -> tuple[int, float, float]:
        """(how many, hole, circle radius)"""
        n, rest = self.mount.split("xM")
        size, circle = rest.split("@")
        return int(n), float(size) + 0.3, float(circle) / 2

    @property
    def disc(self) -> float:
        _, hole, r = self.screws
        return r + hole / 2 + 1.4

    @property
    def id(self) -> str:
        return f"printed_{self.prop_mm * 10:.0f}_{self.mount.lower().replace('.', '').replace('@', '_')}_{self.wider:g}"

    @property
    def blocked(self) -> float:
        """Share of a prop disc covered by its three ribs, outside the motor."""
        r = self.prop_mm / 2
        return RIBS * RIB_W * (r - CAN) / (pi * r * r)

    @property
    def pack(self) -> float:
        """The widest pack between the strap slots that leaves a millimetre of floor between slot and hoop."""
        end = SLOT_L / 2 - SLOT_W / 2
        return next((w for w in PACKS if hypot(self.a - end, self.a - self.slot(w)) - SLOT_W / 2 - self.outer >= 1), PACKS[-1])

    @staticmethod
    def slot(pack: float) -> float:
        """How far a strap slot's middle is from the centre line."""
        return pack / 2 + 0.5 + SLOT_W / 2

    @property
    def tail(self) -> tuple[float, float]:
        """x range of the pad behind the rear hoops, where the flow sensor sticks."""
        return -(self.a + self.outer) - 6, -self.a

    def windows(self, x: int, y: int) -> list[float]:
        """Angles of the windows in the hoop at corner (x, y), in degrees. None where it meets its neighbours or a post."""
        keep = degrees(acos(min(1.0, self.a / self.outer)) + 0.12 + 0.75 * WINDOW / self.outer)
        meets = (180 if x > 0 else 0, 270 if y > 0 else 90)
        turns = [360 / WINDOWS * (k + 0.5) for k in range(WINDOWS)]
        return [t for t in turns if min(abs((t - m + 180) % 360 - 180) for m in meets) > keep]

    @property
    def volume(self) -> float:
        """mm3. The solid that gets printed agrees within a few percent (tests/test_frame.py)."""
        r, a = (self.inner + self.outer) / 2, self.a
        hoop = 2 * pi * r * WALL * (HIGH - LOW) - len(self.windows(1, 1)) * WINDOW**2 * WALL
        n, hole, _ = self.screws
        discs = (pi * self.disc**2 - n * pi * hole**2 / 4 - pi * 2.5**2) * FLOOR
        ribs = RIBS * RIB_W * ((self.inner - self.disc) * FLOOR + (self.inner - CAN) * (RIB_H - FLOOR))
        star = ((2 * a) ** 2 - pi * self.outer**2) * FLOOR - 2 * SLOT_L * SLOT_W * FLOOR  # square between the motors, less four quarter circles
        posts = 4 * (pi * POST_R**2 * 0.7 - pi * SCREW**2 / 4) * (HIGH - LOW - FLOOR)
        x0, x1 = self.tail
        edge = [max(0.0, a - sqrt(max(0.0, self.outer**2 - (x + a) ** 2))) for x in (x0 + (x1 - x0) * (i + 0.5) / 20 for i in range(20))]
        tail = sum(2 * min(8.0, e) for e in edge) * (x1 - x0) / 20 * FLOOR
        return 4 * (hoop + discs + ribs) + star + posts + tail

    @property
    def mass_g(self) -> float:
        return self.volume * DENSITY

    @property
    def across(self) -> float:
        side = 2 * (self.a + self.outer)
        return max(side, side / 2 - self.tail[0])


@cache
def part(prop_mm: float, mount: str, wider: float = 0.0) -> Part:
    f = Frame(prop_mm, mount, wider)
    why = "Worked out from the drawing, not weighed. PETG at 1.27 g/cm³."
    return Part.model_validate({
        "id": f.id, "category": "frame", "name": f"Printed {prop_mm:g} mm guard frame", "manufacturer": "you", "vendor_url": PAGE,
        "price_usd": round(f.mass_g / 1000 * USD_PER_KG * WASTE, 2), "price_checked": "2026-12-22", "mass_g": round(f.mass_g, 1),
        "provides": ["prop_guards"],
        "specs": {"wheelbase_mm": round(f.a * 2 * sqrt(2), 2), "ducted": True, "prop_mm": prop_mm, "motor_mount": mount, "fc_mount_mm": BOARD,
                  "battery_slot_mm": f.pack, "printed": True, "blocked": round(f.blocked, 4), "across_mm": round(f.across, 1)},
        "assumed": {"mass_g": why, "price_usd": f"Filament at ${USD_PER_KG:g} a kilo, with {WASTE - 1:.0%} waste. A printer isn't counted."},
        "sources": [{"url": PAGE, "method": "made", "quote": "Drawn by Bonkbuild for this machine", "fields": ["price_usd", "mass_g", "specs"]}],
    })  # fmt: skip


def read(part_id: str) -> Frame | None:
    """The numbers back out of an id. None for anything that isn't a printed frame."""
    try:
        kind, prop, mount, circle, wider = part_id.split("_")
        n, size = mount.split("xm")
        size, circle = (s if len(s) == 1 else f"{s[0]}.{s[1:]}" for s in (size, circle))
        f = Frame(int(prop) / 10, f"{int(n)}xM{size}@{circle}", float(wider))
        return f if kind == "printed" and f.id == part_id and float(size) and float(circle) else None
    except ValueError:
        return None


def by_id(part_id: str) -> Part | None:
    f = read(part_id)
    return f and part(f.prop_mm, f.mount, f.wider)
