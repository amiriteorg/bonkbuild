"""What holds the pieces together: how much bolts, a weld or wood screws take, with half of it left. Metal by EN 1993-1-8, wood by EN 1995-1-1."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, pi, sqrt

G = 9.81
RESERVE = 2.0  # like everything else here: load it with half of what it takes
SAFE = 1.25  # what the standard itself takes off for bolts and welds
GRADES = {"4.6": (400.0, 0.6), "8.8": (800.0, 0.6), "10.9": (1000.0, 0.5), "a2-70": (700.0, 0.6)}  # MPa where it breaks, and how much of that sideways
PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2.0, 16: 2.0, 20: 2.5, 24: 3.0, 30: 3.5}  # ISO 261, coarse
# MPa that the wall of a hole takes, when it is at least two bolts away from the edge. Metal: 2.5 × 2/3 × what it breaks at (S235 360, 6060 T5 160), less the
# standard's share. Wood: EN 1995-1-1, 8.5.1.1, for light wood and less its share. Plastic and carbon: twice what we load them with.
HOLE = {"steel": 480.0, "aluminium": 213.0, "pine": 16.0, "plywood": 28.0, "pla": 30.0, "petg": 26.0, "carbon": 200.0}
WELD = {"steel": 360 / (3**0.5 * 0.8 * SAFE), "aluminium": 80 / SAFE}  # MPa. Aluminium: 6060 T5 next to the weld, which the heat made soft
WOOD = {"pine": 320.0, "plywood": 450.0}  # kg/m³, the light ones among them
GRIP = 6.0  # a wood screw has to go in this many times its own thickness (8.7.2)
END = 3.0  # into the end of a board it takes this many times less sideways, and no pull at all (8.3.1.2)


@dataclass
class Use:
    share: float  # of what we allow
    what: str  # the thing that gives way first


def area(d: float) -> float:
    """mm² of a bolt where its thread is (ISO 898-1)."""
    pitch = PITCH.get(d) or min(PITCH.items(), key=lambda x: abs(x[0] - d))[1]
    return pi / 4 * (d - 0.9382 * pitch) ** 2


def bolt(d: float, grade: str) -> tuple[float, float]:
    """N that one takes along itself, and N sideways."""
    breaks, sideways = GRADES[grade]
    return 0.9 * breaks * area(d) / SAFE, sideways * breaks * area(d) / SAFE


def bolts(d: float, grade: str, n: float, aside: float, out: float, stuff: str | None, wall: float) -> Use:
    """`aside` is the N across all of them together, `out` the N that pulls on the worst one."""
    along, across = bolt(d, grade)
    push = aside / n
    ways = [Use(push / across + out / (1.4 * along), "the bolt"), Use(out / along, "the bolt")]
    if stuff in HOLE and wall > 0:
        ways.append(Use(push / (HOLE[stuff] * d * wall), "the wall of the hole"))
    worst = max(ways, key=lambda u: u.share)
    return Use(worst.share * RESERVE, worst.what)


def weld(a: float, wide: float, high: float, aside: float, out: float, turn: float, stuff: str) -> Use:
    """A seam `a` thick on both sides, `high` long, and with `wide` also along the top and the bottom. `turn` in N·mm."""
    section = a * (wide * high + high**2 / 3)
    pull = turn / section + out / (2 * a * (wide + high))
    return Use(hypot(pull, aside / (2 * a * high)) / WELD[stuff] * RESERVE, "the weld")


def screw(d: float, through: float, deep: float, stuff: str, end: bool) -> tuple[float, float]:
    """N that one wood screw takes along itself, and N sideways: the least of the six ways a joint of two boards gives way (8.2.2)."""
    rho = WOOD[stuff]
    hole = 0.082 * rho * d**-0.3  # MPa, not drilled first
    bends = 0.3 * 600 * (1.1 * 0.65 * d) ** 2.6  # N·mm, at the bottom of its thread
    r, flat = deep / through, hole * through * d

    def tilts(t: float) -> float:
        return 1.05 * hole * t * d / 3 * (sqrt(4 + 12 * bends / (hole * d * t**2)) - 1)

    both = flat / 2 * (sqrt(1 + 2 * (1 + r + r**2) + r**2) - (1 + r))
    sideways = min(flat, hole * deep * d, both, tilts(through), tilts(deep), 1.15 * sqrt(2 * bends * hole * d))
    return 0.0 if end else 10 * (rho / 350) ** 0.8 * d * deep, sideways / (END if end else 1)


def screws(d: float, n: float, through: float, deep: float, aside: float, out: float, stuff: str, end: bool) -> Use:
    """Like bolts. `through` is the board under the head, `deep` how far it goes into the other one."""
    along, across = screw(d, through, deep, stuff, end)
    pull = out / along if along else 99.0 if out > 0 else 0.0
    return Use(hypot(aside / n / across, pull) * RESERVE, "the end of the board" if out > 0 and end else "the wood")
