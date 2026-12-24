"""Does what dives withstand the water? Its walls, worked out from the drawn hull.

Tubes and domes give way by caving in, long before their material breaks. How early depends on how slender they are, just as with a column. The sums
are those of Kirkland and Bett (Oak Ridge National Laboratory, PVP2022-78354), who compared them with more than 500 tests: long and short tubes after
Mises, Windenburg and Trilling, domes at half of what theory gives a perfect ball, and Johnson's curve where the material gives way first.
Flat walls and lids bend, so they get the usual sums for plates.

Compared with 87 tubes of steel and brass that A. P. Carman crushed in 1917 and three printed from resin in Rhode Island in 2024
(tests/measured/crushed.csv), see docs/THINGS.md. Seals, holes, scratches, sun and months under load aren't in it.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import pi, sqrt
from typing import Any

from .kernel import Poly
from .water import _area, _round, _within

SPARE = 2.5  # how many times its depth a wall has to hold. A maker of acrylic tubes for divers rates its own at 1 in 2.2 to 3.6 of this sum
SLICES = 40
TURNS = ((0, 0, 0), (0, -90, 0), (90, 0, 0))  # what lies along z after it: z, x, y


def _gives(slender: float, stiff: float, breaks: float) -> float:
    """MPa in the wall when it caves in."""
    x = slender / sqrt(2 * pi**2 * stiff / breaks)
    return breaks * (1 - 0.5 * x * x) if x < 1 else 0.5 * breaks / x**2


def tube(d: float, wall: float, long: float, stiff: float, breaks: float) -> float:
    """MPa around it that crush a tube. `d` is its outside, `long` from one end that holds it round to the other."""
    r = d / wall
    far, near = 3 * r, 2.75 * r**0.75 * sqrt(max(1e-3, long / d - 0.447 / sqrt(r)))
    a = min(r, 15.0)
    return 2 * wall / d * _gives((far**-a + near**-a) ** (-1 / a), stiff, breaks)


def dome(r: float, wall: float, stiff: float, breaks: float) -> float:
    """MPa on a part of a ball. `r` is the radius of its outside."""
    return 2 * wall / r * _gives(5.711 * sqrt(r / wall), stiff, breaks)


def lid(d: float, wall: float, breaks: float) -> float:
    """MPa on a flat round plate that only rests on its edge, a third stretch at most (Poisson 0.3)."""
    return breaks / 1.24 * (2 * wall / d) ** 2


def panel(a: float, b: float, wall: float, breaks: float) -> float:
    """MPa on a flat side of a box, held along all four edges by its neighbors (Roark)."""
    a, b = max(a, b), min(a, b)
    share = min(0.5, 0.308 + 0.19 * (a / b - 1) / 0.6)
    return breaks / share * (wall / b) ** 2


@dataclass
class Wall:
    what: str  # tube, dome, lid, side
    thick: float  # mm
    wide: float  # mm: the outside of a tube, the radius of a dome, the short side of what is flat
    long: float  # mm
    pieces: list[int]  # which of the solids it is

    def holds(self, stiff: float, breaks: float) -> float:
        """MPa that this wall takes before it gives way."""
        if self.what == "tube":
            return tube(self.wide, self.thick, self.long, stiff, breaks)
        if self.what == "dome":
            return dome(self.wide, self.thick, stiff, breaks)
        return lid(self.wide, self.thick, breaks) if self.what == "lid" else panel(self.long, self.wide, self.thick, breaks)


def _near(p: tuple[float, float], poly: Poly) -> float:
    best = float("inf")
    for (x0, y0), (x1, y1) in zip(poly, [*poly[1:], poly[0]], strict=True):
        dx, dy = x1 - x0, y1 - y0
        t = max(0.0, min(1.0, ((p[0] - x0) * dx + (p[1] - y0) * dy) / (dx * dx + dy * dy or 1.0)))
        best = min(best, (p[0] - x0 - t * dx) ** 2 + (p[1] - y0 - t * dy) ** 2)
    return sqrt(best)


def _out(polys: list[Poly], at: tuple[float, float], way: int, axis: int) -> tuple[float, float] | None:
    """Along `axis` from `at`: where the thickest wall on the way out begins, and where it ends."""
    hits = []
    for p in polys:
        for a, b in zip(p, [*p[1:], p[0]], strict=True):
            if (a[1 - axis] > at[1 - axis]) != (b[1 - axis] > at[1 - axis]):
                x = a[axis] + (at[1 - axis] - a[1 - axis]) / (b[1 - axis] - a[1 - axis]) * (b[axis] - a[axis])
                if (x - at[axis]) * way > 0:
                    hits.append((x - at[axis]) * way)
    hits.sort()
    runs = list(zip(hits[::2], hits[1::2], strict=False))
    return max(runs, key=lambda r: r[1] - r[0]) if runs else None


def _has(k: Any, solid: Any, z: float, p: tuple[float, float]) -> bool:
    return sum(_within(p, q) for q in k.polys(k.slice(solid, z))) % 2 == 1


def walls(k: Any, solids: list[Any]) -> list[Wall]:
    """What stands between the largest room of this hull and the water."""
    ways = []
    for turn in TURNS:
        parts = [k.put(s, turn, (0, 0, 0)) for s in solids]
        hull = k.join(parts)
        b = k.bounds(hull)
        dz = (b[5] - b[2]) / SLICES
        rooms = []
        for i in range(SLICES):
            polys = k.polys(k.slice(hull, b[2] + dz * (i + 0.5)))
            hole = max((p for p in polys if _area(p) < 0), key=lambda p: -_area(p), default=None)
            rooms.append((hole, polys))
        size = [-_area(h) if h else 0.0 for h, _ in rooms]
        top = max(range(SLICES), key=lambda i: size[i])
        if not size[top]:
            return []
        low = high = top
        while low and size[low - 1] >= 0.5 * size[top]:
            low -= 1
        while high < SLICES - 1 and size[high + 1] >= 0.5 * size[top]:
            high += 1
        run = rooms[low : high + 1]
        round_ = sum(4 * pi * -_area(h) / _round(h) ** 2 > 0.95 for h, _ in run) >= 0.7 * len(run)
        ways.append((round_, dz * len(run), b[2] + dz * (low + high + 1) / 2, run, parts, hull))

    tubes = [i for i, w in enumerate(ways) if w[0]]
    if tubes:
        i = max(tubes, key=lambda i: ways[i][1])
        _, long, z, run, parts, _ = ways[i]
        thin = []
        for h, polys in run[:: max(1, len(run) // 9)]:
            shell = next((p for p in polys if _area(p) > 0 and _within(h[0], p)), None)
            if shell:
                thin.append(min(_near(p, shell) for p in h))
        if not thin:
            return []
        hole = run[len(run) // 2][0]
        wall, inner = sorted(thin)[len(thin) // 4], 2 * sqrt(-_area(hole) / pi)
        xs, ys = [x for x, _ in hole], [y for _, y in hole]
        mid = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)
        spot = (mid[0] + inner / 2 + wall / 2, mid[1])
        out = [Wall("tube", wall, inner + 2 * wall, long, [n for n, s in enumerate(parts) if _has(k, s, z, spot)])]
        out += _ends(k, parts, z, mid, inner)
        return out

    out = []
    for n, (_, _, z, run, parts, hull) in enumerate(ways[:2]):
        hole = run[len(run) // 2][0]
        xs, ys = [x for x, _ in hole], [y for _, y in hole]
        mid, wide = ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2), (max(xs) - min(xs), max(ys) - min(ys))
        polys = k.polys(k.slice(hull, z))
        for axis in (0, 1) if n == 0 else (0,):  # seen from above its four sides, seen along x its floor and its lid
            for way in (-1, 1):
                if hit := _out(polys, mid, way, axis):
                    middle = mid[axis] + way * (hit[0] + hit[1]) / 2
                    spot = (middle, mid[1]) if axis == 0 else (mid[0], middle)
                    a, b_ = wide[1 - axis], ways[n][1]
                    out.append(Wall("side", hit[1] - hit[0], min(a, b_), max(a, b_), [i for i, s in enumerate(parts) if _has(k, s, z, spot)]))
    return out


def _ends(k: Any, parts: list[Any], z: float, mid: tuple[float, float], inner: float) -> list[Wall]:
    """What closes a tube: a dome where its inside bulges out, a flat lid where not."""
    lying = [k.put(k.put(s, (0, 0, 0), (-mid[0], -mid[1], -z)), (90, 0, 0), (0, 0, 0)) for s in parts]  # its axis along y, through 0
    cut, out = k.polys(k.slice(k.join(lying), 0.0)), []
    c = 0.3 * inner
    for way in (-1, 1):
        hits = [_out(cut, (x, 0.0), way, 1) for x in (0.0, c / 2, c)]
        if any(h is None for h in hits):
            continue
        bulge, thick = hits[0][0] - hits[2][0], min(h[1] - h[0] for h in hits)
        who = [i for i, s in enumerate(lying) if _has(k, s, 0.0, (0.0, way * (hits[0][0] + hits[0][1]) / 2))]
        if bulge > 0.05 * inner:
            out.append(Wall("dome", thick, (c * c + bulge * bulge) / (2 * bulge) + thick, inner, who))
        else:
            out.append(Wall("lid", thick, inner, inner, who))
    return out
