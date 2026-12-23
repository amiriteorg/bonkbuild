"""Does it float, upright and level, and what does it take to push it? Worked out from the drawn hull, not from a rule of thumb.

The hull is cut into level slices from its keel up. What a slice keeps out of the water is the solid itself and every hollow the water can't get
into. Adding slices until they weigh as much as the whole thing gives the waterline, and from there come the usual figures of a ship: where the
buoyancy pushes, how it changes when it heels, and how long and wide the waterline is.

Friction follows the ITTC 1957 line. What waves take is a curve fitted to 1018 towing tank measurements of yacht hulls, by how slender the hull is
(tests/measured/hulls.csv). On hulls left out of the fit, nine of ten results were between 24 % too low and 20 % too high.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, log10, radians, sin
from typing import Any

from .kernel import Poly

FRESH, SALT = 0.998e-3, 1.025e-3  # g per mm³
NU = 1.14e-6  # m²/s, fresh water at 15 °C
WAVES = [  # Froude number, drag per 1000 of its weight when its waterline is 5.5 times the cube root of its volume, and how much slender helps
    (0.0, 0.0, 0.0), (0.1, 0.088, 0.0), (0.15, 0.154, 0.0), (0.2, 0.497, 0.0), (0.25, 1.24, 0.0), (0.3, 3.01, 0.1), (0.35, 6.23, 0.2), (0.4, 17.2, 0.67),
    (0.45, 39.1, 1.14), (0.5, 64.9, 1.52), (0.55, 83.8, 1.91), (0.6, 98.0, 1.78), (0.65, 104.0, 1.65), (0.7, 109.0, 1.53), (0.8, 114.0, 1.29),
    (1.15, 205.0, 1.17),
]  # fmt: skip
SLICES = 48
SHAFT = 12.0  # mm. A smaller hole in the hull is there for a shaft or a cable, and gets sealed
TILTS = (10, 20, 30, 45, 60, 75, 90, 120, 150)


@dataclass
class Float:
    draft: float  # mm of it that are under water
    deck: float  # mm from the water to the top of the hull
    gm: float  # mm, how far the point it swings around lies above its weight
    trim: float  # degrees, nose down or up
    heel: float  # degrees, to one side
    back: float  # degrees it can be tipped and still comes back. 180: always
    long: float  # mm, of the waterline
    wide: float
    wet: float  # mm² of hull that touch water
    sunk: float  # mm³ under water
    off: tuple[float, float] = (0.0, 0.0)  # mm along x and y from the middle of what holds it up to the middle of its weight

    def froude(self, speed: float) -> float:
        return speed / (9.81 * self.long / 1000) ** 0.5

    def drag(self, speed: float) -> float:
        """N at this speed in m/s."""
        long = self.long / 1000
        if speed <= 0 or long <= 0:
            return 0.0
        rub = 0.075 / (log10(max(2e4, speed * long / NU)) - 2) ** 2
        fn = min(self.froude(speed), WAVES[-1][0])
        a, b = next((a, b) for a, b in zip(WAVES, WAVES[1:], strict=False) if fn <= b[0])
        pull, helps = (a[i] + (b[i] - a[i]) * (fn - a[0]) / (b[0] - a[0]) for i in (1, 2))
        slender = self.long / max(1.0, self.sunk) ** (1 / 3)
        return 0.5 * 998 * speed**2 * self.wet * 1e-6 * rub + 998 * 9.81 * self.sunk * 1e-9 * pull / 1000 * (5.5 / slender) ** helps


def _area(p: Poly) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]], strict=True)) / 2


def _sum(polys: list[Poly]) -> tuple[float, float, float, float, float]:
    """Area, its two first moments and its two second moments, about the origin."""
    a = mx = my = ixx = iyy = 0.0
    for p in polys:
        for (x0, y0), (x1, y1) in zip(p, [*p[1:], p[0]], strict=True):
            c = x0 * y1 - x1 * y0
            a += c / 2
            mx += (x0 + x1) * c / 6
            my += (y0 + y1) * c / 6
            ixx += (x0 * x0 + x0 * x1 + x1 * x1) * c / 12
            iyy += (y0 * y0 + y0 * y1 + y1 * y1) * c / 12
    return a, mx, my, ixx, iyy


@dataclass
class _Sunk:
    z: float
    volume: float
    at: tuple[float, float, float]
    plane: tuple[float, ...]
    polys: list[Poly]
    wet: float
    all_wet: list[list[list[Poly]]]  # outlines of every wet room, slice by slice


@dataclass
class _Room:
    """A part of a slice without material: the outside, or a hollow."""

    core: Any  # without the outer SHAFT / 2 all around, so rooms that only a small hole joins are two
    box: tuple[float, float, float, float]
    outside: bool
    sums: tuple[float, ...]
    edge: float
    outlines: list[Poly]


def _rooms(k: Any, hull: Any, z: float, sea: Poly) -> list[_Room]:
    polys = k.polys(k.grown(k.less(k.flat([sea]), k.slice(hull, z)), -SHAFT / 2))
    out = []
    for p in (p for p in polys if _area(p) > 0):
        core = [p, *(q for q in polys if _area(q) < 0 and _within(q[0], p) and not any(_area(p) > _area(r) > 0 and _within(q[0], r) for r in polys))]
        xs, ys = [x for x, _ in p], [y for _, y in p]
        flat = k.flat(core)
        all_ = k.polys(k.grown(flat, SHAFT / 2))
        outside = min(xs) < min(x for x, _ in sea) + SHAFT
        walls = [q for q in all_ if not outside or _area(q) < 0]
        out.append(_Room(flat, (min(xs), min(ys), max(xs), max(ys)), outside, _sum(all_), sum(map(_round, walls)), all_))
    return out


def _round(p: Poly) -> float:
    return sum(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 for a, b in zip(p, [*p[1:], p[0]], strict=True))


def _within(at: tuple[float, float], p: Poly) -> bool:
    x, y, odd = *at, False
    for (x0, y0), (x1, y1) in zip(p, [*p[1:], p[0]], strict=True):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) / (y1 - y0) * (x1 - x0):
            odd = not odd
    return odd


def _joined(k: Any, a: _Room, b: _Room) -> bool:
    """One lies over the other, so water gets from one to the other."""
    if any(a.box[i] > b.box[i + 2] or b.box[i] > a.box[i + 2] for i in (0, 1)):
        return False
    return sum(map(_area, k.polys(k.common(a.core, b.core)))) > 1


@dataclass
class Dive:
    """A hull that is all under water."""

    volume: float  # mm³ that keep water out, hollows with it
    at: tuple[float, float, float]
    outside: list[tuple[float, list[Poly]]]  # height and outlines of what the water around it fills

    def has(self, p: tuple[float, float, float]) -> bool:
        """Is this point in the hull or in one of its dry rooms?"""
        z, polys = min(self.outside, key=lambda o: abs(o[0] - p[2]))
        thick = self.outside[1][0] - self.outside[0][0]
        around = sum(_within(p[:2], q) for q in polys)  # 0: farther out than the sea we drew. 1: in the water. 2: in a hole of it, so in the hull
        return abs(z - p[2]) <= thick and around > 0 and around % 2 == 0


def dive(k: Any, hull: Any) -> Dive | None:
    """None when it has no room that stays dry."""
    b = k.bounds(hull)
    dz = (b[5] - b[2]) / SLICES
    solid = sum(_area(p) for i in range(SLICES) for p in k.polys(k.slice(hull, b[2] + dz * (i + 0.5)))) * dz
    s, out = _sink(k, hull, None), []
    if not s or s.volume < solid * 1.05:
        return None
    for i, wet in enumerate(s.all_wet):
        out.append((b[2] + dz * (i + 0.5), [p for outlines in wet for p in outlines]))
    return Dive(s.volume, s.at, out)


def _sink(k: Any, hull: Any, volume: float | None) -> _Sunk | None:
    """Puts it into the water until it has pushed away `volume`. None when all of it goes under. Without a volume it is held under.

    Slice by slice the water rises. It gets into a hollow from the outside or from another wet one, from above, below or the side, through
    anything wider than SHAFT that is under water. A hollow that fills no longer carries, from its floor up, and it sinks deeper."""
    b = k.bounds(hull)
    dz = (b[5] - b[2]) / SLICES
    sea = [(b[0] - 50, b[1] - 50), (b[3] + 50, b[1] - 50), (b[3] + 50, b[4] + 50), (b[0] - 50, b[4] + 50)]
    full, rooms, wet, ways = _sum([sea]), [], [], []  # ways: from a room of one slice to one of the slice above it
    for i in range(SLICES):
        rooms.append(_rooms(k, hull, b[2] + dz * (i + 0.5), sea))
        wet.append({n for n, r in enumerate(rooms[i]) if r.outside or i == 0 or volume is None and i == SLICES - 1})  # water below, and above when it dives
        ways.append([(n, m) for n, r in enumerate(rooms[i - 1] if i else []) for m, q in enumerate(rooms[i])
                     if not (r.outside and q.outside) and _joined(k, r, q)])  # fmt: skip
        new = True
        while new:
            new = False
            for j in range(1, i + 1):
                for n, m in ways[j]:
                    if (n in wet[j - 1]) != (m in wet[j]):
                        wet[j - 1].add(n)
                        wet[j].add(m)
                        new = True
        sums = [tuple(f - sum(rooms[j][n].sums[q] for n in wet[j]) for q, f in enumerate(full)) for j in range(i + 1)]
        under = sum(s[0] for s in sums[:i]) * dz
        if volume is None:
            if i < SLICES - 1:
                continue
            part = 1.0
        elif sums[i][0] <= 0 or under + sums[i][0] * dz < volume * (1 - 1e-9):
            continue
        else:
            part = min(1.0, max(0.0, (volume - under) / (sums[i][0] * dz)))
        thick = [*[dz] * i, dz * part]
        v = sum(s[0] * h for s, h in zip(sums, thick, strict=True))
        m = [sum(s[q] * h for s, h in zip(sums, thick, strict=True)) for q in (1, 2)]
        up = sum(s[0] * h * (b[2] + dz * j + h / 2) for j, (s, h) in enumerate(zip(sums, thick, strict=True)))
        skin = sum(sum(rooms[j][n].edge for n in wet[j]) * h for j, h in enumerate(thick)) + max(s[0] for s in sums)  # its sides, and its bottom
        polys = [p[::-1] for n in wet[i] for p in rooms[i][n].outlines if not (rooms[i][n].outside and _area(p) > 0)]
        return _Sunk(b[2] + dz * (i + part), v, (m[0] / v, m[1] / v, up / v), sums[i], polys, skin,
                     [[rooms[j][n].outlines for n in wet[j]] for j in range(i + 1)])  # fmt: skip
    return None


def floats(k: Any, hull: Any, grams: float, weight: tuple[float, float, float], salt: bool = False) -> Float | None:
    """None when it sinks. `weight` is the middle of all its weight."""
    volume = grams / (SALT if salt else FRESH)
    s = _sink(k, hull, volume)
    if not s:
        return None
    b = k.bounds(hull)
    xs, ys = [p[0] for q in s.polys for p in q], [p[1] for q in s.polys for p in q]
    size = max(xs) - min(xs), max(ys) - min(ys)
    a, mx, my, ixx, iyy = s.plane
    about = ixx - mx * mx / a, iyy - my * my / a  # about the middle of the waterline: across x, across y
    side = 0 if size[0] < size[1] else 1  # the narrow way is where it tips over
    low = s.at[2] - weight[2]
    gm, gl = low + about[side] / volume, low + about[1 - side] / volume
    off = weight[side] - s.at[side], weight[1 - side] - s.at[1 - side]
    back = 0.0
    if gm > 0:
        back = 180.0
        for tilt in TILTS:  # turned around its long axis, floating at the same weight
            turn = (0, tilt, 0) if side == 0 else (tilt, 0, 0)
            t = _sink(k, k.put(hull, turn, (0, 0, 0)), volume)
            if not t or _arm(t, weight, tilt, side) <= 0:
                back = float(tilt)
                break
    return Float(draft=s.z - b[2], deck=b[5] - s.z, gm=gm, trim=degrees(atan2(abs(off[1]), max(gl, 0.1))), heel=degrees(atan2(abs(off[0]), max(gm, 0.1))),
                 back=back, long=max(size), wide=min(size), wet=s.wet, sunk=volume,
                 off=(weight[0] - s.at[0], weight[1] - s.at[1]))  # fmt: skip


def _arm(t: _Sunk, weight: tuple[float, float, float], tilt: float, side: int) -> float:
    """mm between the pull of its weight and the push of the water. Above 0 they turn it back up."""
    r = radians(tilt)
    c, s = (1 - sin(r) ** 2) ** 0.5 * (1 if tilt <= 90 else -1), sin(r)
    x, y, z = weight
    if side == 0:  # around y: x goes down with a positive tilt
        return t.at[0] - (x * c + z * s)
    return (y * c - z * s) - t.at[1]
