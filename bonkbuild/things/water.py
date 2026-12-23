"""Does it float, upright and level, and what does it take to push it? Worked out from the drawn hull, not from a rule of thumb.

The hull is cut into level slices from its keel up. What a slice keeps out of the water is the solid itself and every hollow with a floor under
it. Adding slices until they weigh as much as the whole thing gives the waterline, and from there come the usual figures of a ship: where the
buoyancy pushes, how it changes when it heels, and how long and wide the waterline is.

Friction follows the ITTC 1957 line. What waves take is a coarse curve over the Froude number, so the drag can be off by half.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import atan2, degrees, log10, radians, sin
from typing import Any

from .kernel import Poly

FRESH, SALT = 0.998e-3, 1.025e-3  # g per mm³
NU = 1.14e-6  # m²/s, fresh water at 15 °C
WAVES = [(0.0, 0.0), (0.2, 0.0008), (0.25, 0.0012), (0.3, 0.002), (0.35, 0.0035), (0.4, 0.006), (0.45, 0.0095), (0.5, 0.012), (0.6, 0.011), (0.8, 0.008),
         (1.2, 0.005)]  # fmt: skip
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
        rub = 0.075 / (log10(max(2e4, speed * long / NU)) - 2) ** 2 * 1.25
        fn = min(self.froude(speed), WAVES[-1][0])
        slim = min(2.5, max(0.3, (6 / (self.long / max(1.0, self.sunk) ** (1 / 3))) ** 2))
        wave = next(b + (c - b) * (fn - a) / (d - a) for (a, b), (d, c) in zip(WAVES, WAVES[1:], strict=False) if fn <= d) * slim
        return 0.5 * 998 * speed**2 * self.wet * 1e-6 * (rub + wave)


def _area(p: Poly) -> float:
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]], strict=True)) / 2


def _dry(k: Any, polys: list[Poly], below: list[Poly] | None) -> list[Poly]:
    """The outlines that keep water out. A hollow is wet when water comes up into it from the slice below, through more than a hole for a shaft."""
    out = [p for p in polys if _area(p) > 0]
    under = below and _flat(k, below)
    for p in polys:
        if _area(p) < 0 and (not under or k.polys(k.grown(k.less(_flat(k, [p[::-1]]), under), -SHAFT / 2))):
            out.append(p)
    return out


def _flat(k: Any, polys: list[Poly]) -> Any:
    return k.slice(k.pull(polys, 1), 0.5)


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
    plane: tuple[float, float, float, float, float]
    polys: list[Poly]
    wet: float


def _sink(k: Any, hull: Any, volume: float) -> _Sunk | None:
    """Puts it into the water until it has pushed away `volume`. None when all of it goes under."""
    b = k.bounds(hull)
    dz = (b[5] - b[2]) / SLICES
    below, v, m, wet, first = None, 0.0, [0.0, 0.0, 0.0], 0.0, 0.0
    for i in range(SLICES):
        z = b[2] + dz * (i + 0.5)
        polys = _dry(k, k.polys(k.slice(hull, z)), below)
        s = _sum(polys)
        edge = sum(((q[0] - p[0]) ** 2 + (q[1] - p[1]) ** 2) ** 0.5 for o in polys for p, q in zip(o, [*o[1:], o[0]], strict=True))
        wet += max(0.0, s[0] - first)  # the bottom, as far as it faces down
        first = max(first, s[0])
        part = min(1.0, (volume - v) / (s[0] * dz)) if s[0] > 0 else 1.0
        now = s[0] * dz * part
        v += now
        m = [m[0] + s[1] * dz * part, m[1] + s[2] * dz * part, m[2] + now * (z - dz / 2 + dz * part / 2)]
        wet += edge * dz * part
        if v >= volume * (1 - 1e-9) and s[0] > 0:
            return _Sunk(z - dz / 2 + dz * part, v, (m[0] / v, m[1] / v, m[2] / v), s, polys, wet)
        below = polys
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
