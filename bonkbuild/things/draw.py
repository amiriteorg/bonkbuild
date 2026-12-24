"""From sizes and shapes to solids."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from math import acos, atan2, cos, pi, radians, sin, sqrt, tan
from typing import Any

from . import kernel
from .kernel import Poly, Tri, circle
from .model import Piece, Shape, Thing
from .sums import value

HOLES = {"M3": (3.4, 6.4), "M4": (4.5, 8.4), "M5": (5.5, 10.4), "M6": (6.6, 12.6), "M8": (9.0, 16.6), "wood4": (4.5, 8.6), "wood5": (5.5, 10.6)}
MOST = 200  # copies of one shape
PLAY = 0.1  # mm off every flank, or printed gears jam


@dataclass
class Made:
    """One piece, drawn: as it is made, and every place it goes."""

    piece: Piece
    solid: Any
    mesh: Tri
    placed: list[tuple[Any, tuple[float, ...]]] = field(default_factory=list)  # solid in place, and x, y, z, turn
    full: bool = False  # printed without a hollow inside

    @property
    def size(self) -> tuple[float, float, float]:
        v = self.mesh[0]
        return tuple(max(p[i] for p in v) - min(p[i] for p in v) for i in range(3))  # type: ignore[return-value]


def rounded(w: float, h: float, r: float) -> Poly:
    r = max(0.0, min(r, w / 2 - 0.01, h / 2 - 0.01))
    if r < 0.05:
        return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    n = kernel.around(2 * r) // 4
    return [(x + r * cos(pi / 2 * (q + i / n)), y + r * sin(pi / 2 * (q + i / n)))
            for q, (x, y) in enumerate(((w / 2 - r, h / 2 - r), (r - w / 2, h / 2 - r), (r - w / 2, r - h / 2), (w / 2 - r, r - h / 2))) for i in range(n + 1)]


def soft(points: Poly, r: float) -> Poly:
    """Corners cut to an arc, as large as the sides beside them allow."""
    if r <= 0:
        return points
    out: Poly = []
    for i, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[i - 1], points[(i + 1) % len(points)]
        ux, uy, vx, vy = ax - x, ay - y, bx - x, by - y
        lu, lv = sqrt(ux * ux + uy * uy), sqrt(vx * vx + vy * vy)
        if min(lu, lv) < 1e-6:
            continue
        half = acos(max(-1.0, min(1.0, (ux * vx + uy * vy) / lu / lv))) / 2
        if half > 1.54 or half < 0.03:
            out.append((x, y))
            continue
        back = min(r / tan(half), lu / 2.01, lv / 2.01)
        q = back * tan(half)
        p0, p1 = (x + ux / lu * back, y + uy / lu * back), (x + vx / lv * back, y + vy / lv * back)
        mx, my = ux / lu + vx / lv, uy / lu + vy / lv
        k = q / sin(half) / sqrt(mx * mx + my * my)
        cx, cy = x + mx * k, y + my * k
        a0, a1 = atan2(p0[1] - cy, p0[0] - cx), atan2(p1[1] - cy, p1[0] - cx)
        d = (a1 - a0 + pi) % (2 * pi) - pi
        n = max(2, kernel.around(2 * q) // 8)
        out += [(cx + q * cos(a0 + d * j / n), cy + q * sin(a0 + d * j / n)) for j in range(n + 1)]
    return out


def gear(z: int, m: float) -> Poly:
    """An involute gear with a pressure angle of 20°, as almost every gear has."""
    if not 6 <= z <= 300 or m <= 0:
        raise ValueError(f"a gear needs 6 to 300 teeth, not {z}")
    r, a = m * z / 2, radians(20)
    base, tip, root = r * cos(a), r + m, r - 1.25 * m
    inv = tan(a) - a
    half = pi / (2 * z) + inv - PLAY / r  # half a tooth, as an angle at the base circle
    low = max(base, root)
    flank = []
    for i in range(7):
        q = low + (tip - low) * i / 6
        t = sqrt(max(0.0, (q / base) ** 2 - 1))
        flank.append((q, max(half - (t - atan2(t, 1)), 0.02 / z)))
    out: Poly = []
    for k in range(z):
        mid = 2 * pi * k / z
        side = ([(root, half)] if root < base else []) + flank
        out += [(q * cos(mid - w), q * sin(mid - w)) for q, w in side] + [(q * cos(mid + w), q * sin(mid + w)) for q, w in reversed(side)]
    return out


class Draw:
    def __init__(self, thing: Thing, own: Mapping[str, float] | None = None) -> None:
        self.thing, self.k = thing, kernel.engine()
        self.known = thing.numbers(dict(own or {}))

    def _(self, x: Any, *, least: float | None = None, what: str = "") -> float:
        if x is None:
            raise ValueError(f"{what} is missing")
        v = value(x, self.known)
        if least is not None and v < least:
            raise ValueError(f"{what} comes to {v:g}, it needs at least {least:g}" + (f" (`{x}`)" if isinstance(x, str) else ""))
        return v

    def spot(self, s: Any) -> tuple[float, float, float]:
        return tuple(self._(v) for v in s)  # type: ignore[return-value]

    def one(self, s: Shape) -> Any:
        k, _ = self.k, self._
        if s.kind == "box":
            if s.size is None:
                raise ValueError("a box needs `size`")
            x, y, z = (_(v, least=0.05, what="a side of a box") for v in s.size)
            return k.pull([rounded(x, y, _(s.round or 0))], z)
        if s.kind == "cylinder":
            d, h = _(s.d, least=0.05, what="a cylinder's d"), _(s.h, least=0.05, what="a cylinder's h")
            top = d if s.d2 is None else _(s.d2, least=0)
            if d >= top:
                return k.pull([circle(d)], h, 0, top / d)
            return k.put(k.pull([circle(top)], h, 0, d / top), (180, 0, 0), (0, 0, h))
        if s.kind == "ball":
            r = _(s.d, least=0.1, what="a ball's d") / 2
            n = kernel.around(2 * r) // 2
            half = [(r * cos(pi * i / n - pi / 2), r * sin(pi * i / n - pi / 2)) for i in range(n + 1)]
            return k.spin([(max(0.0, x), y) for x, y in half], kernel.around(2 * r))
        if s.kind in ("outline", "spin"):
            if not s.points:
                raise ValueError(f"{s.kind} needs `points`")
            pts = [(_(x), _(y)) for x, y in s.points]
            pts = pts if _area(pts) > 0 else pts[::-1]
            if s.kind == "spin":
                if min(x for x, _y in pts) < -1e-6:
                    raise ValueError("a spin has a radius below 0")
                return k.spin(pts, kernel.around(2 * max(x for x, _y in pts)))
            return k.pull([soft(pts, _(s.round or 0))], _(s.h, least=0.05, what="an outline's h"), _(s.twist or 0), _(1 if s.top is None else s.top, least=0))
        if s.kind == "gear":
            wheel = gear(round(_(s.teeth, what="teeth")), _(s.module, least=0.2, what="module"))
            return k.pull([wheel], _(s.h, least=0.05, what="a gear's h"), _(s.twist or 0))
        if s.kind == "screw":
            if s.screw is None:
                raise ValueError("a screw needs `screw`, such as M4")
            (d, head), h = HOLES[s.screw], _(s.h, least=0.5, what="a screw's h")
            sink = min((head - d) / 2, h * 0.8)
            return k.join([k.put(k.pull([circle(d)], h + 2), (0, 0, 0), (0, 0, -1)),
                           k.put(self.one(Shape(kind="cylinder", d=head - 2 * sink, d2=head, h=sink)), (0, 0, 0), (0, 0, h - sink)),
                           k.put(k.pull([circle(head)], 40), (0, 0, 0), (0, 0, h - 0.01))])  # fmt: skip
        if not s.of:
            raise ValueError(f"a {s.kind} needs `of`")
        if s.kind == "loft":
            if len(s.of) < 2:
                raise ValueError("a loft needs at least two shapes in `of`")
            each = [self.copies(x) for x in s.of]
            return k.join([k.hull(a + b) for a, b in zip(each, each[1:], strict=False)])
        return k.hull([c for x in s.of for c in self.copies(x)])

    def copies(self, s: Shape) -> list[Any]:
        """A shape everywhere it goes."""
        if s.when is not None and not self._(s.when):
            return []
        a, turn, at = self.one(s), self.spot(s.turn), self.spot(s.at)
        n = 1 if s.n is None else round(self._(s.n))
        if n > MOST:
            raise ValueError(f"{n} copies of one shape. {MOST} is the most")
        if s.ring:
            first = self.k.put(a, turn, at)
            out = [self.k.put(first, (0, 0, 360 * i / n), (0, 0, 0)) if i else first for i in range(n)]
        else:
            dx, dy, dz = self.spot(s.step or (0, 0, 0))
            out = [self.k.put(a, turn, (at[0] + dx * i, at[1] + dy * i, at[2] + dz * i)) for i in range(n)]
        for axis in s.mirror or "":
            out += [self.k.flip(x, axis) for x in out]
        return out

    def piece(self, p: Piece) -> Made:
        now: Any = None
        for i, s in enumerate(p.shapes):
            try:
                xs = self.copies(s)
                if not xs:
                    continue
                if s.do == "add":
                    now = self.k.join(([] if now is None else [now]) + xs)
                elif now is None:
                    raise ValueError("there is nothing to cut yet")
                else:
                    now = self.k.cut(now, xs) if s.do == "cut" else self.k.both(now, self.k.join(xs))
            except ValueError as e:
                raise ValueError(f"{p.label}, shape {i + 1} ({s.kind}): {e}") from e
        if now is None or self.k.empty(now):
            raise ValueError(f"{p.label}: nothing is left of it")
        low = self.k.bounds(now)[2]
        if p.make in ("print", "cut") and abs(low) > 0.001:  # it lies on the bed
            now = self.k.put(now, (0, 0, 0), (0, 0, -low))
        out = Made(p, now, self.k.tris(now))
        spots = [tuple(self._(v) for v in q) for q in p.at]
        if p.n is not None:
            dx, dy, dz = self.spot(p.step or (0, 0, 0))
            n = round(self._(p.n))
            if n > MOST:
                raise ValueError(f"{p.label}: {n} copies. {MOST} is the most")
            x, y, z, *turn = spots[0]
            spots = [(x + dx * i, y + dy * i, z + dz * i, *turn) for i in range(n)] + spots[1:]
        out.placed = [(self.k.put(now, q[3:], q[:3]), q) for q in spots]
        return out

    def all(self) -> list[Made]:
        out = [self.piece(p) for p in self.thing.pieces]
        return [m for m in out if m.placed]


def _area(p: Poly) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]], strict=True)) / 2
