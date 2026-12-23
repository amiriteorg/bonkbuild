"""What it stands on: how much a thin leg carries before it bends out to the side and folds."""

from __future__ import annotations

from dataclasses import dataclass
from math import cos, pi, radians, sin, sqrt
from typing import Any

from .draw import Made
from .kernel import Poly

CROOKED = 0.49  # how much a real bar is bent already, curve c of EN 1993-1-1. Tubes that were rolled cold belong there
SWAYS = 2.0  # nothing keeps the top from moving sideways, so it folds like one of twice the length
SLIM = 10  # shorter than this many times its width it doesn't fold
UPRIGHT = 0.9  # the share of its length that goes straight up


@dataclass
class Post:
    made: Made
    n: int  # how many stand under it
    long: float  # mm
    area: float  # mm²
    least: float  # mm⁴, about the axis that bends most easily

    def carries(self, allowed: float, stiff: float) -> float:
        """N that one takes, with the same reserve as everything else: half of where the material gives way."""
        folds = pi**2 * stiff * self.least / (SWAYS * self.long) ** 2
        return self.area * allowed * left(sqrt(self.area * 2 * allowed / folds))


def left(slender: float) -> float:
    """The share of its strength a bar still has, by how slender it is (EN 1993-1-1, 6.3.1.2)."""
    f = 0.5 * (1 + CROOKED * (slender - 0.2) + slender**2)
    return min(1.0, 1 / (f + sqrt(max(0.0, f * f - slender**2))))


def weakest(polys: list[Poly]) -> tuple[float, float]:
    """Area, and the least second moment about any axis through its middle."""
    a = sx = sy = xx = yy = xy = 0.0
    for p in polys:
        for (x0, y0), (x1, y1) in zip(p, [*p[1:], p[0]], strict=True):
            c = x0 * y1 - x1 * y0
            a += c / 2
            sx += (x0 + x1) * c / 6
            sy += (y0 + y1) * c / 6
            xx += (x0 * x0 + x0 * x1 + x1 * x1) * c / 12
            yy += (y0 * y0 + y0 * y1 + y1 * y1) * c / 12
            xy += (x0 * y1 + 2 * x0 * y0 + 2 * x1 * y1 + x1 * y0) * c / 24
    if a <= 0:
        return 0.0, 0.0
    xx, yy, xy = xx - sx * sx / a, yy - sy * sy / a, xy - sx * sy / a
    return a, (xx + yy) / 2 - sqrt(((xx - yy) / 2) ** 2 + xy * xy)


def _up(turn: tuple[float, ...], axis: int) -> float:
    """How much of a piece's own x, y or z points up once it is turned: x first, then y, then z."""
    rx, ry = radians(turn[0]), radians(turn[1])
    return abs((-sin(ry), sin(rx) * cos(ry), cos(rx) * cos(ry))[axis])


def posts(k: Any, made: list[Made]) -> list[Post]:
    """Its legs, when thin legs are all it stands on. Otherwise nothing."""
    boxes = [(m, at, k.bounds(s)) for m in made for s, at in m.placed]
    floor, top = min(b[2] for *_, b in boxes), max(b[5] for *_, b in boxes)
    out: list[Post] = []
    for m in made:
        feet = [(at, b) for q, at, b in boxes if q is m and b[2] < floor + 0.05 * (top - floor) and b[5] - b[2] > 0.25 * (top - floor)]
        if not feet:
            continue
        axis = max(range(3), key=lambda i: m.size[i])
        long, wide = m.size[axis], sorted(m.size)[1]
        if long < SLIM * wide or any(_up(at[3:], axis) < UPRIGHT for at, _ in feet):
            return []  # a board, a block or a leg that leans carries it, and those need another sum
        lying = k.put(m.solid, ((0, -90, 0), (90, 0, 0), (0, 0, 0))[axis], (0, 0, 0))
        b = k.bounds(lying)
        cuts = [weakest(k.polys(k.slice(lying, b[2] + (b[5] - b[2]) * i / 10))) for i in range(1, 10)]
        area, least = min((c for c in cuts if c[0] > 0), key=lambda c: c[1], default=(0.0, 0.0))
        if area <= 0 or least <= 0:
            return []
        out.append(Post(m, len(feet), long, area, least))
    return out
