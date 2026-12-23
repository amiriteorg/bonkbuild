"""What holds the pieces together: how much a group of bolts or a weld takes, by EN 1993-1-8 and with half of it left."""

from __future__ import annotations

from dataclasses import dataclass
from math import hypot, pi

G = 9.81
RESERVE = 2.0  # like everything else here: load it with half of what it takes
SAFE = 1.25  # what the standard itself takes off for bolts and welds
GRADES = {"4.6": (400.0, 0.6), "8.8": (800.0, 0.6), "10.9": (1000.0, 0.5), "a2-70": (700.0, 0.6)}  # MPa where it breaks, and how much of that sideways
PITCH = {2: 0.4, 2.5: 0.45, 3: 0.5, 4: 0.7, 5: 0.8, 6: 1.0, 8: 1.25, 10: 1.5, 12: 1.75, 14: 2.0, 16: 2.0, 20: 2.5, 24: 3.0, 30: 3.5}  # ISO 261, coarse
# MPa that the wall of a hole takes, when it is at least two bolts away from the edge. Metal: 2.5 × 2/3 × what it breaks at (S235 360, 6060 T5 160), less the
# standard's share. Wood: EN 1995-1-1, 8.5.1.1, for light wood and less its share. Plastic and carbon: twice what we load them with.
HOLE = {"steel": 480.0, "aluminium": 213.0, "pine": 16.0, "plywood": 28.0, "pla": 30.0, "petg": 26.0, "carbon": 200.0}
WELD = {"steel": 360 / (3**0.5 * 0.8 * SAFE), "aluminium": 80 / SAFE}  # MPa. Aluminium: 6060 T5 next to the weld, which the heat made soft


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
