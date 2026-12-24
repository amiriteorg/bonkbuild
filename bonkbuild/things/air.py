"""What air does to it: propellers with the motors that turn them, and wings. Pure sums in SI, checked against measurements in tests/test_measured.py."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import exp, log, pi, sqrt
from typing import Any

RHO = 1.225  # kg/m³ at sea level and 15 °C
G = 9.81

# Thrust and power of a propeller, fitted to about 23 000 wind tunnel points of the UIUC Propeller Database (Brandt, Deters, Ananda, Dantsker, Selig):
# two to four blades, 4 to 21 in, pitch 0.25 to 1.25 of the diameter. Nine out of ten lie within a quarter of it.
THRUST = (-2.044, 0.244, -0.323, 0.046, 0.775, -0.312, 0.0, -0.302, -0.235)
POWER = (-2.421, 1.598, 0.388, -0.118, 0.899, 0.304, -0.107, -0.435, -0.318)
ESC = 0.95  # what is left behind the motor controller
REACH = 0.84  # share of the battery's voltage that a motor turns into speed at full power, besides what its wires lose: from 437 bench tests of T-Motor
MORE = 1.2  # hovering on three blades took about that much more than our sum: 581 points of small, fast motors on the bench of T-Motor
ROUGH = 0.010  # drag per skin: 0.0075 to 0.0093 on two small planes that others measured, 0.012 on larger ones with their wheels out
SPAN, SMALL = 0.85, 0.06  # what lift costs: how close a plain wing comes to the ideal one, and what a small one loses besides. Two planes measured in flight
EASY = 1.4  # times the slowest speed. Below that, a small plane that others measured needed up to three times as much power as we work out
FLAT, CURVED = 0.7, 1.0  # the most lift a small wing gives before it stalls: a flat board, one with a real profile


@dataclass(frozen=True)
class Prop:
    d: float  # m
    pitch: float  # m
    blades: float = 2

    def _of(self, k: tuple[float, ...], turns: float, v: float) -> float:
        p = min(1.25, max(0.25, self.pitch / self.d))
        q, s = log(max(turns * self.d**2, 0.7) / 7), v / (turns * self.d) / p
        still = exp(k[0] + k[1] * log(p) + k[2] * log(p) ** 2 + k[3] * q + k[4] * log(self.blades / 2))
        return still * (1 + (k[5] + k[6] * p) * s + (k[7] + k[8] * p) * s * s)

    def thrust(self, turns: float, v: float = 0) -> float:
        """N at so many turns per second, flying forward at v m/s."""
        return self._of(THRUST, turns, v) * RHO * turns**2 * self.d**4

    def power(self, turns: float, v: float = 0) -> float:
        """W at its shaft."""
        return max(0.01, self._of(POWER, turns, v)) * RHO * turns**3 * self.d**5

    def turns(self, newton: float, v: float = 0) -> float:
        """How fast it has to turn for this thrust."""
        return _where(lambda n: self.thrust(n, v), newton, max(1.0, v / self.pitch), 1000)


def _where(f: Callable[[float], float], want: float, lo: float, hi: float) -> float:
    """Where something that rises reaches a value."""
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(mid) < want else (lo, mid)
    return hi


@dataclass(frozen=True)
class Motor:
    kv: float  # turns per minute and volt
    ohm: float
    idle: float  # A it takes with nothing on it

    def takes(self, watts: float, turns: float) -> tuple[float, float]:
        """Volts and amps for this power at the shaft."""
        amps = watts / (turns * 60 / self.kv) + self.idle
        return turns * 60 / self.kv + amps * self.ohm, amps


@dataclass(frozen=True)
class Drive:
    prop: Prop
    motor: Motor
    volts: float  # what the battery gives under load

    def needs(self, newton: float, v: float = 0) -> tuple[float, float]:
        """W from the battery for this thrust, and the share of full voltage. More than 1 means it can't."""
        turns = self.prop.turns(newton, v)
        volts, amps = self.motor.takes(self.prop.power(turns, v), turns)
        return volts * amps / ESC * (MORE if self.prop.blades > 2 and not v else 1), volts / (self.volts * REACH)

    def full(self, v: float = 0) -> tuple[float, float]:
        """Thrust in N and amps of the motor at full power."""
        turns = _where(lambda n: self.motor.takes(self.prop.power(n, v), n)[0], self.volts * REACH, 1, self.motor.kv * self.volts / 60)
        return max(0.0, self.prop.thrust(turns, v)), self.motor.takes(self.prop.power(turns, v), turns)[1]


def guess(kv: float, grams: float) -> tuple[float, float]:
    """Ohm, and amps with nothing on it, of an outrunner whose data sheet doesn't say. Fitted to 205 motors of T-Motor and iFlight from 8 g up,
    from racing drones to heavy lifters. Eight of ten lie between a quarter less and half more."""
    return 0.0355 * (kv / 1000) ** -1.24 * (grams / 100) ** -1.36, 1.74 * (kv / 1000) ** 0.84 * (grams / 100) ** 0.99


@dataclass(frozen=True)
class Wing:
    """What lifts at one place along the length: a wing with both its halves, or a tailplane. x points forward."""

    area: float  # m²
    span: float  # m
    at: float  # m, where its lift pulls: a quarter behind its front edge
    chord: float  # m, the mean one that balance is counted in
    curved: bool  # it has a real profile

    @property
    def slender(self) -> float:
        return self.span**2 / self.area

    @property
    def slope(self) -> float:
        """How much more it lifts for a steeper angle, per radian."""
        return 2 * pi * self.slender / (2 + sqrt(self.slender**2 + 4))


Cut = tuple[float, float, bool]  # rear edge and front edge in mm, and whether it has a profile


def _slice(polys: list[list[tuple[float, float]]]) -> Cut | None:
    """A wing cut through along the flight. Points are x and height."""
    pts = [q for p in polys for q in p]
    if not pts or max(pts)[0] - min(pts)[0] < 1:
        return None
    back, front = min(pts), max(pts)
    long, mid, cuts = front[0] - back[0], (back[0] + front[0]) / 2, []
    for p in polys:
        for a, b in zip(p, [*p[1:], p[0]], strict=True):
            if (a[0] < mid) != (b[0] < mid):
                cuts.append(a[1] + (b[1] - a[1]) * (mid - a[0]) / (b[0] - a[0]))
    if not cuts:
        return back[0], front[0], False
    thick, bow = max(cuts) - min(cuts), abs((max(cuts) + min(cuts)) / 2 - (back[1] + front[1]) / 2)
    return back[0], front[0], thick > 0.06 * long or bow > 0.02 * long


def wings(k: Any, solids: list[Any], n: int = 24) -> list[Wing]:
    """The wings among these solids, the largest first. Halves at the same place along the length are one wing, with the body between them."""
    boxes = [(k.bounds(s), k.put(s, (90, 0, 0), (0, 0, 0))) for s in solids]
    groups: list[list[Any]] = []
    for b in sorted(boxes, key=lambda b: b[0][0] - b[0][3]):
        for g in groups:
            lo, hi = min(q[0][0] for q in g), max(q[0][3] for q in g)
            if min(hi, b[0][3]) - max(lo, b[0][0]) > 0.5 * (b[0][3] - b[0][0]):
                g.append(b)
                break
        else:
            groups.append([b])
    out = []
    for g in groups:
        lo, hi = min(q[0][1] for q in g), max(q[0][4] for q in g)
        cuts: dict[int, Cut] = {}
        for i in range(n):
            y = lo + (hi - lo) * (i + 0.5) / n
            if c := _slice([p for b, s in g if b[1] < y < b[4] for p in k.polys(k.slice(s, y))]):
                cuts[i] = c
        if not cuts:
            continue
        full = [cuts[min(cuts, key=lambda j: abs(i - j))] for i in range(n)]  # noqa: B023  the wing goes on through the body
        step, chords = (hi - lo) / n / 1000, [(c[1] - c[0]) / 1000 for c in full]
        area = sum(chords) * step
        at = sum((c[1] / 1000 - w / 4) * w for c, w in zip(full, chords, strict=True)) * step / area
        out.append(Wing(area, (hi - lo) / 1000, at, sum(w * w for w in chords) * step / area, sum(c[2] for c in full) > n / 2))
    return sorted(out, key=lambda w: -w.area)


@dataclass(frozen=True)
class Plane:
    wings: list[Wing]
    wet: float  # m² that air rubs on
    newton: float  # what it weighs

    @property
    def stall(self) -> float:
        """The slowest it can fly, m/s."""
        w = self.wings[0]
        return sqrt(2 * self.newton / (RHO * w.area * (CURVED if w.curved else FLAT)))

    @property
    def neutral(self) -> float:
        """Where the lift pulls that comes with a steeper angle, m along x. The weight has to be in front of it."""
        main, up, at = self.wings[0], 0.0, 0.0
        for w in self.wings:
            wake = 0.9 * max(0.2, 1 - 2 * main.slope / (pi * main.slender)) if w is not main and w.at < main.at else 1.0
            share = w.slope * w.area * wake
            up, at = up + share, at + share * w.at
        return at / up

    @property
    def _pull(self) -> float:
        """What making lift costs: N times q."""
        w = self.wings[0]
        return self.newton**2 / w.area * (1 / (pi * w.slender * SPAN) + SMALL)

    def drag(self, v: float) -> float:
        """N at v m/s, flying level."""
        q = 0.5 * RHO * v * v
        return q * ROUGH * self.wet + self._pull / q

    @property
    def best(self) -> tuple[float, float]:
        """The speed at which it glides furthest, and how many meters it goes for one of height."""
        v = max(EASY * self.stall, sqrt(2 / RHO * sqrt(self._pull / (ROUGH * self.wet))))
        return v, self.newton / self.drag(v)


def shares(at: list[tuple[float, float]], x: float, y: float) -> list[float]:
    """How much of the weight at x, y each lifting propeller takes so that it hangs level, as evenly as possible. They come to 1."""
    size = max(max(abs(p[0] - x), abs(p[1] - y)) for p in at) or 1.0
    rows = [(1.0, (p[0] - x) / size, (p[1] - y) / size) for p in at]
    m = [[sum(r[i] * r[j] for r in rows) + (1e-9 if i == j else 0) for j in range(3)] + [float(i == 0)] for i in range(3)]
    for i in range(3):
        top = max(range(i, 3), key=lambda q: abs(m[q][i]))
        m[i], m[top] = m[top], m[i]
        for j in range(3):
            if j != i:
                f = m[j][i] / m[i][i]
                m[j] = [a - f * b for a, b in zip(m[j], m[i], strict=True)]
    k = [m[i][3] / m[i][i] for i in range(3)]
    return [sum(a * b for a, b in zip(k, r, strict=True)) for r in rows]
