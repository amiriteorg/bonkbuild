"""A quadcopter for a load, from parts of the big list: which motor, propeller, battery and tube, and the frame that holds them.

Every pair of motor and propeller here was measured by the maker of the motor. The numbers between the measured points follow from momentum theory.
The choice is the cheapest set that lifts the load, lasts long enough and has twice the thrust it weighs. docs/PHYSICS.md has the sums.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cache
from math import cos, log, pi, radians, sin, sqrt
from typing import Any

from .. import physics as ph
from ..db import default_db
from ..library.find import folder, mine, read
from ..library.item import Item
from .air import Prop
from .model import Air, Buy, Circuit, Device, Goal, Join, Piece, Pin, Rotor, Shape, Size, Thing, Wire

BOARD, GPS, RADIO = "micoair743v2_aio_45a", "micoair_mg_a01", "radiomaster_ep1"
BOARD_A, BOARD_W = 45.0, 6.0  # what the board's motor controllers give each motor, and what board, GPS and receiver take
CALM = 0.85  # of that, no more
SPARE = 2.0  # thrust over weight. ArduPilot: "target your copter design weight so that it hovers at approximately 50% throttle"
ROOM, BARE = 1.12, 1.03  # how much more than asked for, so that a sum that is a little off doesn't matter, and what has to do if nothing has that
WASH = 1.04  # more power than on the bench, because the arms stand in the wind of the propellers
AIR = 0.08  # between two propellers, as a share of their diameter
ALLOW, SAG = 60.0, 0.012  # MPa in the arms and how far they give at full thrust, as a share of their length
E_TUBE = 64000.0  # MPa, along the tube, from the maker
SOFT = 0.85  # how much slower an arm may swing than a tube held in stone, because printed clamps and plywood give. Our guess
SLIP = 0.05  # how far off the speed of a propeller may be. From one measured point to another of its maker it is less, from the wind tunnel 8 % at most
SHAKE = 3.0  # how much larger than a slow push the shaking of an unbalanced propeller may get in an arm. At that the two are about a fifth apart
FEW = {"3": 3, "4": 4, "6": 6}
PLANES = re.compile(r"^(?!.*multi).*(?:fixed.wing|vtol)|\bA[TXM]\d", re.I)  # motors for planes, whose propellers aren't for hovering


@dataclass(frozen=True, eq=False)
class Drive:
    """A motor with a propeller that its maker tested it with."""

    motor: Item
    prop: Item
    cells: int
    volts: float  # on the bench
    d: float  # mm
    pitch: float  # mm
    points: tuple[tuple[float, float], ...]  # g and W
    kv: float
    rpm: tuple[float, ...] = ()  # at those points

    def watts(self, grams: float) -> float:
        """W for this thrust. Between two measured points the share of the ideal rotor's power changes evenly."""
        good = [(g, ph.ideal_hover_w(g, self.d) / w) for g, w in self.points]
        if grams <= good[0][0]:
            share = good[0][1]
        elif grams >= good[-1][0]:
            share = good[-1][1]
        else:
            share = next(e0 + (e1 - e0) * (grams - g0) / (g1 - g0) for (g0, e0), (g1, e1) in zip(good, good[1:], strict=False) if grams <= g1)
        return ph.ideal_hover_w(grams, self.d) / share

    def gives(self, watts: float) -> float:
        """g for this power."""
        lo, hi = 1.0, 2 * self.points[-1][0]
        for _ in range(30):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self.watts(mid) < watts else (lo, mid)
        return lo

    def full(self) -> tuple[float, float]:
        """g and A at full power on a battery that is half empty."""
        v = self.cells * ph.V_LOADED["LiPo"]
        k = min(1.0, (v / self.volts) ** 2)
        g, w = self.points[-1]
        return g * k, w * k**1.5 / v


@dataclass(frozen=True, eq=False)
class Pack:
    item: Item
    cells: int
    mah: float
    amps: float
    plug: str

    @property
    def wh(self) -> float:
        return self.cells * 3.7 * self.mah / 1000

    @property
    def size(self) -> tuple[float, float, float]:
        a, b, c = sorted(self.item.size_mm or [0, 0, 0], reverse=True)
        return a, b, c


@dataclass(frozen=True, eq=False)
class Tube:
    item: Item
    out: float
    inner: float
    meter: float  # g

    @property
    def second(self) -> float:
        return pi / 64 * (self.out**4 - self.inner**4)


@cache
def _list(id: str) -> tuple[Item, ...]:
    """One list of the library, the newer of two. The whole library would take a browser too long."""
    got = [read(p) for d in (folder(), mine()) if (p := d / f"{id}.jsonl").exists()]
    return tuple(max(got, key=lambda q: q[0]["checked"])[1]) if got else ()


def _n(text: str | None) -> float:
    m = re.search(r"\d+(?:\.\d+)?", text or "")
    return float(m[0]) if m else 0.0


@cache
def drives() -> tuple[Drive, ...]:
    props: dict[tuple[float, float], Item] = {}
    for i in _list("tmotor"):
        if i.kind == "propeller" and i.usd and i.grams and (m := re.fullmatch(r"T-Motor (P|NS) ([\d.]+)x([\d.]+) propeller", i.name)):
            at = (float(m[2]), float(m[3]))
            if at not in props or m[1] == "P":
                props[at] = i
    out = []
    for i in _list("tmotor"):
        if i.kind != "bldc" or not (i.usd and i.grams and i.size_mm) or PLANES.search(i.name):
            continue
        for k, v in i.specs.items():
            m = re.fullmatch(r"Measured at ([\d.]+) V with ([\d.]+)x([\d.]+) in", k)
            points = tuple(sorted((float(g), float(w)) for g, w in re.findall(r"(\d+) g for (\d+) W", v)))
            rpm = tuple(sorted(float(n) for n in re.findall(r"at (\d+) rpm", v)))  # more thrust takes more turns
            rpm = rpm if len(rpm) == 3 else ()  # an older list doesn't say
            cells = FEW.get(f"{float(m[1]) / 3.9:.0f}") if m else None
            if m and cells and len(points) == 3 and (prop := props.get((float(m[2]), float(m[3])))):
                out.append(Drive(i, prop, cells, float(m[1]), float(m[2]) * 25.4, float(m[3]) * 25.4, points, _n(i.specs.get("KV")), rpm))
    return tuple(out)


@cache
def packs() -> tuple[Pack, ...]:
    out = []
    for i in _list("gensace"):
        cells, mah = _n(i.specs.get("Cells")), _n(i.specs.get("Capacity"))
        amps = _n(i.specs.get("Continuous current")) or _n(i.specs.get("Discharge")) * mah / 1000 * ph.C_DERATE
        if i.kind != "battery" or not (i.usd and i.grams and i.size_mm and amps) or cells not in FEW.values():
            continue
        if not cells * 3.6 < _n(i.specs.get("Voltage")) < cells * 3.9 or not 1.4 < 1000 * i.grams / (i.size_mm[0] * i.size_mm[1] * i.size_mm[2]) < 3:
            continue  # a slip in the list: no pack is that light or that heavy for its size
        if not 110 < cells * 3.7 * mah / i.grams < (300 if mah >= 10_000 else 190):
            continue  # only large packs of the newest kind are that light
        out.append(Pack(i, int(cells), mah, amps, i.specs.get("Plug", "")))
    return tuple(out)


@cache
def tubes() -> tuple[Tube, ...]:
    """Carbon tubes with a measured weight, the lightest first."""
    out = []
    for i in _list("carbon"):
        wide, inner = _n(i.specs.get("Outside Diameter (OD)")), _n(i.specs.get("Inside Diameter (ID)"))
        if "woven" in i.id and i.grams and i.usd and i.size_mm and 8 <= wide <= 30 and wide - inner >= 2:
            out.append(Tube(i, wide, inner, i.grams * 1000 / i.size_mm[0]))
    return tuple(sorted(out, key=lambda t: t.meter))


@cache
def best(cells: int) -> tuple[Pack, ...]:
    """Batteries that no other beats in price, weight, energy and current at once."""
    some = [p for p in packs() if p.cells == cells]
    return tuple(p for p in some if not any(
        q is not p and q.item.usd <= p.item.usd and q.item.grams <= p.item.grams and q.wh >= p.wh and q.amps >= p.amps for q in some))  # type: ignore[operator]


@dataclass(frozen=True, eq=False)
class Frame:
    """The sizes that follow from the propeller, the tubes and the battery. mm."""

    far: float  # from the middle to a motor
    first: float  # to the inner clamps
    second: float  # to the outer clamps
    end: float  # to where the tube ends
    stand: float  # to a leg
    across: float  # how wide a clamp is
    ply: float
    metal: float  # how thick the plate under a motor is
    grams: float
    hz: float  # how fast an arm swings by itself, times a second

    @property
    def corner(self) -> float:
        return self.second + 13

    @property
    def half(self) -> float:
        """Half the width of the plates."""
        return (self.corner + self.across / 2 + 1) / sqrt(2)

    def rod(self, side: float) -> tuple[float, float]:
        """Where one of the two outer bolts of an arm goes through the plates."""
        q = side * (self.across / 2 - 5.5)
        return (self.second - q) / sqrt(2), (self.second + q) / sqrt(2)


@dataclass(frozen=True, eq=False)
class Plan:
    drive: Drive
    pack: Pack
    arm: Tube
    leg: Tube
    frame: Frame
    grams: float  # everything, with the load
    usd: float
    minutes: float
    spare: float
    hover: float  # W
    shake: float  # what its arms make of an unbalanced propeller

    def good(self, minutes: float, room: float = 1.0) -> bool:
        return self.minutes >= room * minutes and self.spare >= room * SPARE


def reach(d: float) -> float:
    """From the middle to a motor, mm."""
    return round(d * (1 + AIR) / sqrt(2) / 5 + 0.5) * 5


def holds(t: Tube, newton: float, long: float) -> bool:
    """Whether it carries this at its end without bending much."""
    return newton * long * t.out / 2 / t.second <= ALLOW and newton * long**2 / (3 * E_TUBE * t.second) <= SAG


def swings(t: Tube, long: float, tip: float) -> float:
    """Hz at which an arm swings by itself, held at one end with `tip` g on the other. Of its own weight 24 % counts."""
    return sqrt(3e6 * E_TUBE * t.second / long**3 / max(1.0, tip + 0.24 * t.meter * long / 1000)) / (2 * pi)


def shakes(hz: float, slow: float, fast: float) -> float:
    """How much an arm that swings `hz` times a second makes of a push that comes slow to fast times a second. Little damping, so it is left out."""
    a, b = (1 - SLIP) * slow / hz, (1 + SLIP) * fast / (SOFT * hz)
    return 99.0 if a <= 1 <= b else min(99.0, max(1 / abs(1 - r * r) for r in (a, b)))


def turns(d: Drive, grams: float) -> float:
    """How often a second its propeller turns for this thrust: from the nearest point its maker measured, or else from the wind tunnel."""
    if not d.rpm:
        return Prop(d.d / 1000, d.pitch / 1000).turns(grams / 1000 * 9.81)
    g, n = min(zip((g for g, _ in d.points), d.rpm, strict=True), key=lambda p: abs(log(p[0] / grams)))
    return n / 60 * sqrt(grams / g)


@cache
def _frames(d: Drive, box: tuple[float, float, float], wide: float, high: float) -> tuple[tuple[Frame, Tube, Tube], ...]:
    """The frames for this motor, with room for the box and for a battery that is `wide` and `high`, the one with the lightest arms first."""
    return tuple(f for more in (0.0, 50.0, 100.0) for t in tubes() if (f := _with(t, d, box, wide, high, more)))


def _with(tube: Tube, d: Drive, box: tuple[float, float, float], wide: float, high: float, more: float) -> tuple[Frame, Tube, Tube] | None:
    """The same with this tube, held `more` mm further out than it has to be, which makes it swing faster."""
    md, far, push = d.motor.size_mm[0], reach(d.d), d.full()[0] / 1000 * 9.81  # type: ignore[index]
    across = tube.out + 22
    first = across / 2 + 13
    second = max(first + 45, (wide / 2 + 12) * sqrt(2) - (across / 2 - 5.5), (wide / 2 + 12 + across / 2 - 5.5)) + more
    end = far - max(0.35 * md + 5, md / 2 - 5)
    stand = max(second + 40, (min(box[0], box[1]) / 2 + 25) * sqrt(2))
    tall = 68 + box[2] + high + tube.out
    leg = next((t for t in tubes() if holds(t, 0.25 * 4 * push / SPARE, tall)), None)
    if not leg or stand > end - 45 or second > far - 90 or not holds(tube, push, far - second):
        return None
    ply = 4.0 if push * (far - second) < 6000 else 6.0
    metal = next((t for t in (2.0, 3.0, 4.0) if push * (far - end + 5) * 6 / (max(across, 0.8 * md) * t * t) <= 60), 5.0)
    plate = max(across, 0.8 * md) * (far - end + 20 + 0.45 * md)
    hz = swings(tube, far - second, (d.motor.grams or 0) + (d.prop.grams or 0) + 2.7e-3 * metal * plate + 20)  # 20 g of screws and wires, as we guess
    f = Frame(far, first, second, end, stand, across, ply, metal, 0.0, hz)
    prints = 12 * 0.6e-3 * (tube.out + 6) * across * 20 + 4 * 0.7e-3 * (leg.out + 12) * (tube.out + 12) * (tube.out + 36) + 15
    wood = 0.65e-3 * ply * (2 * 3.6 * f.half**2 + 4 * f.half**2)
    ends = 4 * 2.7e-3 * metal * plate
    grams = prints + wood + ends + 4 * tube.meter * (end - first + 10) / 1000 + 4 * leg.meter * tall / 1000 + 4 * 0.1 * (high + 40) + small(d)
    return replace(f, grams=grams), tube, leg


def small(d: Drive) -> float:
    """g of wires, screws, nuts and straps. A guess that grows with the current."""
    return round(60 + 1.2 * d.full()[1] * reach(d.d) / 250)


def plan(kg: float, minutes: float, box: tuple[float, float, float]) -> Plan:
    """The cheapest set that lifts this for that long. If there is none, the one that comes closest."""
    size = tuple(round(v) for v in box)
    first = _plan(round(kg, 3), round(minutes, 1), size, ROOM)  # type: ignore[arg-type]
    return first if first.good(minutes, ROOM) else _plan(round(kg, 3), round(minutes, 1), size, BARE)  # type: ignore[arg-type]


@cache
def _plan(kg: float, minutes: float, box: tuple[float, float, float], room: float) -> Plan:
    fit: Plan | None = None
    near: tuple[tuple[float, float], Plan] | None = None
    fixed = sum(default_db()[i].mass_g for i in (BOARD, GPS, RADIO))
    cash = sum(default_db()[i].price_usd for i in (BOARD, GPS, RADIO))
    for d in drives():
        full, amps = d.full()
        if amps > CALM * BOARD_A or 4 * full < 1000 * kg:
            continue
        for p in best(d.cells):
            assert p.item.grams and p.item.usd and d.motor.grams and d.motor.usd and d.prop.grams and d.prop.usd
            usd = 4 * (d.motor.usd + d.prop.usd) + p.item.usd + cash
            least = 1000 * kg + p.item.grams + 4 * (d.motor.grams + d.prop.grams)
            if fit and usd >= fit.usd or 4 * full < 1.2 * least or not (all_ := _frames(d, box, p.size[1], p.size[2])):
                continue
            f = min(all_, key=lambda f: (_worst(d, f[0], least + fixed + f[0].grams, 1000 * kg) > SHAKE, f[0].grams))
            if (shake := _worst(d, f[0], least + fixed + f[0].grams, 1000 * kg)) > SHAKE:
                continue
            usd += (4 * f[0].end * f[1].item.usd / f[1].item.size_mm[0] + 4 * 300 * f[2].item.usd / f[2].item.size_mm[0])  # type: ignore[index, operator]
            g = least + fixed + f[0].grams
            volts = p.cells * ph.V_LOADED["LiPo"]
            most = d.gives((p.amps - 0.5) * volts / 4) if 4 * amps > p.amps - 0.5 else full  # the battery may be what gives up first
            watts = 4 * d.watts(g / 4) * WASH + BOARD_W
            hours = p.wh * ph.USABLE / watts
            got = Plan(d, p, f[1], f[2], f[0], g, usd, 60 * (hours**ph.PEUKERT if hours < 1 else hours), 4 * min(full, most) / g, watts, shake)
            if got.good(minutes, room):
                fit = got if not fit or got.usd < fit.usd else fit
            how = (min(got.spare, room * SPARE), min(got.minutes, room * minutes) - usd / 1e5)
            if near is None or how > near[0]:
                near = how, got
    if not (out := fit or near and near[1]):
        raise ValueError(f"no motor in the parts list lifts {kg:g} kg with a box of {box[0]:g} × {box[1]:g} × {box[2]:g} mm")
    return out


def _worst(d: Drive, f: Frame, grams: float, load: float) -> float:
    """How much its arms shake when it hovers, with the load and without."""
    return shakes(f.hz, turns(d, (grams - load) / 4), turns(d, grams / 4))


ASKED = (("kg", 1.0), ("minutes", 15.0), ("long", 160.0), ("wide", 120.0), ("high", 100.0))
LIMITS = {"kg": (0.2, 5.0), "minutes": (5.0, 60.0), "long": (40.0, 400.0), "wide": (40.0, 300.0), "high": (20.0, 300.0)}


def chosen(own: dict[str, float]) -> tuple[Plan, dict[str, float]]:
    """The plan for what the user set, and those numbers."""
    q = {k: min(max(own.get(k, v), LIMITS[k][0]), LIMITS[k][1]) for k, v in ASKED}
    return plan(q["kg"], q["minutes"], (q["long"], q["wide"], q["high"])), q


def thing(own: dict[str, float]) -> Thing:
    p, q = chosen(own)
    d, f, o, lo, bat = p.drive, p.frame, p.arm.out, p.leg.out, p.pack.size
    md, mh = d.motor.size_mm[0], d.motor.size_mm[2]  # type: ignore[index]
    full, amps = d.full()
    push, volts = full / 1000, p.pack.cells * ph.V_LOADED["LiPo"]
    turn = (45.0, 135.0, 225.0, 315.0)
    clear, tray_t, pad = 30.0, f.ply, 8.0
    under = clear + q["high"] + pad  # the tray
    low = under + tray_t + bat[2] + 4  # the lower plate
    mid = low + f.ply + o / 2 + 3  # the middle of the arms
    top = mid + o / 2 + 3  # the upper plate, and the plates of the motors
    legs = mid - o / 2 - 3
    x, y = f.rod(1)
    fc, gps, radio = (default_db()[i] for i in (BOARD, GPS, RADIO))
    N = lambda v: float(round(v, 2))  # noqa: E731

    def ring(r: float, z: float, tilt: float = 0.0) -> list[tuple[Any, ...]]:
        return [(N(r * cos(radians(a))), N(r * sin(radians(a))), N(z), 0.0, tilt, a) for a in turn]

    def tube(id: str, label: str, t: Tube, long: float, at: list, note: str) -> Piece:
        assert t.item.usd and t.item.size_mm
        return Piece(id=id, label=label, make="saw", material="carbon", part=t.item.id, url=t.item.url, usd=round(1000 * t.item.usd / t.item.size_mm[0], 2),
                     shapes=[Shape(kind="cylinder", d=t.out, h=N(long)), Shape(do="cut", kind="cylinder", d=t.inner, h=N(long + 2), at=(0, 0, -1))],
                     at=at, note=note)  # fmt: skip

    def bought(id: str, label: str, i: Any, shapes: list[Shape], at: list, look: str, note: str = "") -> Piece:
        known = isinstance(i, Item)
        return Piece(id=id, label=label, make="buy", part=i.id, url=i.url if known else str(i.vendor_url), grams=i.grams if known else i.mass_g,
                     usd=i.usd if known else i.price_usd, shapes=shapes, at=at, look=look, note=f"{i.name}. {note}".strip())  # type: ignore[arg-type]  # fmt: skip

    def round_(d_: float, h: float, **kw: Any) -> Shape:
        return Shape(kind="cylinder", d=N(d_), h=N(h), **kw)

    c, h = f.corner / sqrt(2), (f.across / 2 + 1) / sqrt(2)
    corners = ((c + h, c - h), (c - h, c + h), (h - c, c + h), (-c - h, c - h), (-c - h, h - c), (h - c, -c - h), (c - h, -c - h), (c + h, h - c))
    outline = [(N(a), N(b)) for a, b in corners]
    away = f.across / 2 - 5.5
    bolts = [round_(4.5, f.ply + 2, do="cut", at=(N((r - s * away) / sqrt(2)), N((r + s * away) / sqrt(2)), -1), n=4, ring=True)
             for r in (f.first, f.second) for s in (-1, 1)]
    board = lambda *more: [Shape(kind="outline", points=outline, h=f.ply), *bolts, *more]  # noqa: E731
    lash = [Shape(do="cut", kind="box", size=(24, 5, f.ply + 2), at=(25 * a, N(b * (bat[1] / 2 + 4)), -1)) for a in (-1, 1) for b in (-1, 1)]
    plate, plate_w = f.far + 0.45 * md - (f.end - 20), max(f.across, 0.8 * md)
    centre = f.end - 20 + plate / 2
    clamp = [Shape(kind="box", size=(o + 6, f.across, 20), round=2), Shape(do="cut", kind="cylinder", d=o + 0.3, h=22, at=(0, 0, -1)),
             Shape(do="cut", kind="box", size=(1.5, f.across / 2 + 1, 22), at=(0, f.across / 4 + 0.5, -1)),
             *[Shape(do="cut", kind="cylinder", d=4.5, h=o + 8, at=(-o / 2 - 4, s * away, 10), turn=(0, 90, 0)) for s in (-1, 1)]]  # fmt: skip
    tee = [Shape(kind="box", size=(lo + 12, max(o, lo) + 12, 28 + o + 6), round=3), Shape(do="cut", kind="cylinder", d=lo + 0.3, h=26, at=(0, 0, -1)),
           Shape(do="cut", kind="cylinder", d=o + 0.3, h=lo + 14, at=(-lo / 2 - 7, 0, 28 + o / 2), turn=(0, 90, 0))]  # fmt: skip
    mast = [round_(28, 4), round_(10, 92), Shape(kind="box", size=(28, 28, 3), at=(0, 0, 92)),
            *[Shape(do="cut", kind="cylinder", d=3.4, h=6, at=(0, s * 10, -1)) for s in (-1, 1)]]  # fmt: skip
    kv = f"{d.kv:.0f} KV"
    name = re.sub(r"(?i)\s*(?:multirotor|fixed wing|uav|brushless|motor|ip\d+|navigator|type|antigravity|high efficiency|power|multi-|[\d-]+s\b|"
                  r"kv ?\d+(?:/kv ?\d+)*|\d+ kv|-(?=\s))", " ", d.motor.name)  # fmt: skip
    name = re.sub(r"[\s-]+$", "", re.sub(r"\s+", " ", name)).strip()
    pieces = [
        Piece(id="lower", label="Lower plate", make="cut", material="plywood", shapes=board(round_(16, f.ply + 2, do="cut", at=(0, 0, -1))),
              at=[(0, 0, N(low), 0, 0, 0)], note="Birch plywood. Seal it with varnish."),
        Piece(id="upper", label="Upper plate", make="cut", material="plywood", shapes=board(round_(16, f.ply + 2, do="cut", at=(0, 0, -1))),
              at=[(0, 0, N(top), 0, 0, 0)], note="Birch plywood. Seal it with varnish."),
        Piece(id="tray", label="Tray under the battery", make="cut", material="plywood",
              shapes=[Shape(kind="box", size=(N(2 * x + 20), N(2 * y + 20), tray_t), round=8),
                      *[round_(4.5, tray_t + 2, do="cut", at=(a * N(x), b * N(y), -1)) for a in (-1, 1) for b in (-1, 1)], *lash],
              at=[(0, 0, N(under), 0, 0, 0)], note="The straps of the battery and of the load go through its four slots."),
        Piece(id="clamp", label="Clamp", material="petg", shapes=clamp,
              at=[*ring(f.first - 10, mid, 90), *ring(f.second - 10, mid, 90), *ring(f.end - 20, mid, 90)],
                  note="Two for each arm between the plates, one under each motor."),
        tube("arm", "Arm", p.arm, f.end - f.first + 10, ring(f.first - 10, mid, 90), "Wear a mask and wet the saw. Carbon dust is bad for lungs."),
        Piece(id="end", label="Plate under a motor", make="cut", material="aluminium",
              shapes=[Shape(kind="box", size=(N(plate), N(plate_w), f.metal), round=4), round_(12, f.metal + 2, do="cut", at=(N(f.far - centre), 0, -1)),
                      *[round_(4.5, f.metal + 2, do="cut", at=(N(f.end - 10 - centre), s * N(away), -1)) for s in (-1, 1)]],
              at=ring(centre, top), note="The holes for the motor's screws aren't in the drawing, because its maker only shows them in a picture. "
                                         "Mark them with the motor."),
        Piece(id="tee", label="Holder for a leg", material="petg", shapes=tee, at=ring(f.stand, mid - 28 - o / 2)),
        tube("leg", "Leg", p.leg, legs, ring(f.stand, 0), "Put a rubber cap on its foot."),
        Piece(id="rod", label="M4 threaded rod", make="saw", material="steel", usd=2.0, shapes=[round_(4, top + f.ply + 6 - under + 6)],
              at=[(a * N(x), b * N(y), N(under - 6), 0, 0, 0) for a in (-1, 1) for b in (-1, 1)],
              note="They hold the outer clamps and carry the tray. A nut above and below each plate."),
        bought("motor", "Motor", d.motor, [round_(md, mh)], ring(f.far, top + f.metal), "black", f"Take the one with {kv}."),
        bought("prop", "Propeller", d.prop, [round_(d.d, 10)], ring(f.far, top + f.metal + mh), "gray",
               "Two that turn left and two that turn right, sold in pairs. The disc is the room it sweeps."),
        bought("battery", "Battery", p.pack.item, [Shape(kind="box", size=bat, round=3)], [(0, 0, N(under + tray_t), 0, 0, 0)], "blue"),
        bought("fc", "Flight controller with motor controllers", fc, [Shape(kind="box", size=(36, 36, 8))], [(0, 0, N(top + f.ply), 0, 0, 0)], "green",
               "On its rubber dampers, arrow forward."),
        Piece(id="mast", label="Mast for the GPS", material="petg", shapes=mast, at=[(-45, 0, N(top + f.ply), 0, 0, 0)]),
        bought("gps", "GPS with compass", gps, [Shape(kind="box", size=(25, 25, 8))], [(-45, 0, N(top + f.ply + 95), 0, 0, 0)], "black",
               "Up there the current of the motors doesn't turn its compass."),
        bought("radio", "Receiver", radio, [Shape(kind="box", size=(10, 10, 3))], [(0, 30, N(top + f.ply), 0, 0, 0)], "black"),
        Piece(id="cable", label="Wires, screws and straps", make="buy", grams=small(d), usd=25, look="red", at=[(0, 0, N(low - 4), 0, 0, 0)],
              shapes=[round_(12, top + f.ply - low + 4)], note="Together, as we guess them. Drawn as the cable from the battery."),
        Piece(id="pad", label="Foam between tray and load", make="buy", grams=5, usd=3, look="black", at=[(0, 0, N(clear + q["high"]), 0, 0, 0)],
              shapes=[Shape(kind="box", size=(N(min(q["long"], 2 * x - 14)), N(min(q["wide"], 2 * y - 14)), pad), round=2)],
              note="So that the nuts under the tray don't press on it, and to take the shaking out."),
        Piece(id="load", label="What it carries", make="buy", grams="1000 * kg", usd=0, look="orange", at=[(0, 0, clear, 0, 0, 0)],
              shapes=[Shape(kind="box", size=("long", "wide", "high"), round=2)], note="Strapped under the tray, with its middle under the middle of "
                                                                                       "the drone."),
    ]  # fmt: skip
    share = f"({N(p.grams)} / all_grams)"
    stress = push * 9.81 * (f.end - f.second) * o / 2 / p.arm.second
    most = min(amps, (p.pack.amps - 0.5) / 4)
    lifts = 4 * min(full, d.gives(most * volts))
    only = ", which is all that it can give" if most < amps else ""
    volts_ = lambda per: round(p.pack.cells * per, 1)  # noqa: E731
    return Thing(
        name="Drone for a load",
        about=f"A quadcopter that carries {q['kg']:g} kg. Motors of T-Motor ({name}, {kv}) with {d.d / 25.4:.0f} inch propellers, a {p.pack.cells}S "
              f"battery with {p.pack.mah / 1000:g} Ah and arms of carbon tube. "
              "It is the cheapest set in the parts list that lifts the load, flies long enough and has "
              "twice the thrust it weighs.",
        sizes=[
            Size(id="kg", label="Carries", value=1.0, min=LIMITS["kg"][0], max=LIMITS["kg"][1], unit="kg",
                 say="payload|load|cargo|package|parcel|carr(?:y|ies|ying)|lift(?:s|ing)?|deliver(?:s|y|ing)?",
                 why="Motors, propellers, battery and arms are picked again for it."),
            Size(id="minutes", label="Flies for", value=15.0, min=LIMITS["minutes"][0], max=LIMITS["minutes"][1], unit="min",
                 say="flight|flights|flying|air|fly",
                 why="Hovering with the load, down to the last 15 % of the battery. A longer flight takes a larger battery and soon larger motors."),
            Size(id="long", label="Length of the load", value=160.0, min=40, max=400, why="Along the way it flies."),
            Size(id="wide", label="Width of the load", value=120.0, min=40, max=300, why="It hangs between the legs, so a wide one takes a wider drone."),
            Size(id="high", label="Height of the load", value=100.0, min=20, max=300, why="The legs grow with it."),
            Size(id="span", label="From motor to motor, across", value=2 * f.far, result=True, why="Larger propellers need less power, and more room."),
            Size(id="hover", label="Power to hover", value=round(p.hover), unit="W", result=True,
                 why="From the maker's measurements, and 4 % more for the arms under the propellers."),
            Size(id="amps", label="Current of one motor at full power", value=round(most, 1), unit="A", result=True,
                 why=f"The controllers on the board take {BOARD_A:.0f} A each."),
        ],
        pieces=pieces,
        goals=[
            Goal(label="Flight time", value=f"{N(p.minutes)} * {share}^1.55", at_least="minutes", unit="min",
                 why=f"Hovering takes about {p.hover:.0f} W. The maker measured this motor with this propeller. Wind and fast flying take more."),
            Goal(label="Thrust", value=f"{N(lifts)} / all_grams", at_least=SPARE, unit="times",
                 why=f"Its motors lift {lifts / 1000:.1f} kg at full power, on a battery that is half empty{only}. ArduPilot asks for twice the weight."),
            Goal(label="Arms at full power", value=N(stress), at_most=ALLOW, unit="MPa",
                 why="The seller says that the tube breaks at about ten times this limit."),
            Goal(label="Shaking of the arms", value=N(p.shake), at_most=SHAKE, unit="times",
                 why=f"No propeller is perfectly balanced. In hover it pulls at its arm {turns(d, (p.grams - 1000 * q['kg']) / 4):.0f} times a second "
                     f"without the load and {turns(d, p.grams / 4):.0f} with it. An arm swings by itself about {f.hz:.0f} times a second. "
                     "The closer the two, the more it makes of that pull."),
        ],
        joins=[
            Join(label="arm between the plates", kg=N(push), arm=N(f.far - f.second), piece="lower", wall=f.ply, n=4, d=4, top=2, lever=N(f.second - f.first)),
            Join(label="motor plate on its clamp", kg=N(push), arm=N(f.far - f.end + 10), piece="end", wall=f.metal, n=2, d=4, top=2, lever=10),
        ],
        buy=[
            Buy(name=f"Bolt M4 × {5 * round((2 * f.ply + o + 14) / 5 + 0.4):.0f} mm with lock nut", n=12, why="Through the plates and the clamps."),
            Buy(name=f"Bolt M4 × {5 * round((f.metal + o + 13) / 5 + 0.4):.0f} mm with lock nut", n=8, why="Motor plates."),
            Buy(name="Nut M4 with washer", n=16, why="On the threaded rods."),
            Buy(name=f"Bolt M3 × {5 * round((o + 12) / 5 + 0.4):.0f} mm with lock nut", n=12, why="Through arms and legs, so that nothing turns or slides."),
            Buy(name="Battery strap 20 mm", n=4, why="Two for the battery, two for the load."),
            Buy(name=f"Battery plug, {p.pack.plug.split('+')[0] or 'XT90'}, and 10 AWG wire", why="Same plug as on the battery, soldered to the board."),
            Buy(name="ELRS remote control 2.4 GHz"), Buy(name=f"LiPo charger for {p.pack.cells}S"),
        ],
        steps=[
            "Print the clamps, the leg holders and the mast in PETG, with four walls. Cut the plates.",
            "Saw arms and legs. Slide a leg holder on each arm, then a clamp on its end, flush with the end of the tube.",
            "Hold a motor on its plate, mark its four holes, drill them, and screw it on with medium thread lock. The screws must not touch its windings.",
            "Bolt the motor plates on the clamps. Lay all arms on a flat table and turn them until every plate lies level.",
            "Put the arms with their clamps between the plates. Every outer clamp gets one threaded rod, all other holes a bolt. "
            "Tighten a little at a time, crosswise.",
            "Drill 3 mm through each clamp and holder with the tube in it, and put an M3 bolt through. Only then is an arm safe.",
            "Hang the tray on the rods, with room for the battery, and push the legs into their holders.",
            "Solder plug and motor wires to the board. Check for a short circuit with a meter before the battery goes on.",
            "Load ArduPilot Copter and ardupilot.param, which is with these files. Calibrate compass, accelerometer, remote control and battery reading.",
            "Without propellers, test every motor in Mission Planner: the order, and which way it turns. Swap two of its wires if it turns the wrong way.",
            "Propellers on. First flight without a load, a meter high, over grass. Then a flight with AutoTune, then with half the load.",
        ],
        care=[
            f"Propellers of {d.d / 25.4:.0f} inch cut to the bone. Take them off for everything on the table, and stay 10 m away when it is armed.",
            f"It weighs {p.grams / 1000:.1f} kg with its load. Never fly it over people. Over 250 g you have to register it, and most countries want "
            "a license and insurance.",
            "A quadcopter falls when one motor stops. For loads that must not fall, take eight motors.",
            "Charge the battery outdoors or on stone, never alone, and don't use a pack that is swollen.",
        ],
        air=Air(rotors=[Rotor(piece="prop", motor="motor", d=N(d.d), pitch=N(d.pitch), volts=N(volts), kv=d.kv, ohm=_ohm(d), idle=_idle(d), amps=BOARD_A)]),
        circuit=Circuit(
            devices=[
                Device(id="battery", label="Battery", part=p.pack.item.id, does="Power for everything.",
                       pins=[Pin(name="+", does="power_out", low=volts_(3.4), high=volts_(4.35 if "HV" in p.pack.item.name else 4.2), ma=1000 * p.pack.amps),
                             Pin(name="-", does="ground")]),
                Device(id="fc", label="Flight controller", part=fc.id, does="Flies it, with a motor controller for each motor on the same board.",
                       pins=[Pin(name="BAT", does="power_in", low=10, high=27, ma=round(4000 * most + 250)), Pin(name="GND", does="ground"),
                             *[Pin(name=f"M{i}", does="out") for i in (1, 2, 3, 4)], Pin(name="5V", does="power_out", low=5, high=5, ma=2000),
                             Pin(name="TX3", does="out"), Pin(name="RX3", does="in"), Pin(name="SDA", does="io"), Pin(name="SCL", does="io"),
                             Pin(name="TX6", does="out"), Pin(name="RX6", does="in")]),
                *[Device(id=f"m{i}", label=f"Motor {i}, {where}", part=d.motor.id, pins=[Pin(name="wires", does="in")]) for i, where in
                  ((1, "front right"), (2, "back left"), (3, "front left"), (4, "back right"))],
                Device(id="gps", label="GPS with compass", part=gps.id, does="Where it is, and which way it points.",
                       pins=[Pin(name="5V", does="power_in", low=4, high=5.5, ma=60), Pin(name="GND", does="ground"), Pin(name="TX", does="out"),
                             Pin(name="RX", does="in"), Pin(name="SDA", does="io"), Pin(name="SCL", does="io")]),
                Device(id="radio", label="Receiver", part=radio.id, does="Hears the remote control.",
                       pins=[Pin(name="5V", does="power_in", low=4.5, high=5.5, ma=100), Pin(name="GND", does="ground"), Pin(name="TX", does="out"),
                             Pin(name="RX", does="in")]),
            ],
            wires=[
                Wire(id="BAT", pins=["battery.+", "fc.BAT"], note="10 AWG or thicker, as short as it goes."),
                Wire(id="GND", pins=["battery.-", "fc.GND", "gps.GND", "radio.GND"], note="From the battery as thick as the plus wire."),
                *[Wire(id=f"MOTOR_{i}", pins=[f"fc.M{i}", f"m{i}.wires"], note="Three wires in any order. Swap two if it turns the wrong way.")
                  for i in (1, 2, 3, 4)],
                Wire(id="V5", pins=["fc.5V", "gps.5V", "radio.5V"]), Wire(id="GPS_RX", pins=["fc.TX3", "gps.RX"]), Wire(id="GPS_TX", pins=["fc.RX3", "gps.TX"]),
                Wire(id="SDA", pins=["fc.SDA", "gps.SDA"]), Wire(id="SCL", pins=["fc.SCL", "gps.SCL"]),
                Wire(id="RADIO_RX", pins=["fc.TX6", "radio.RX"]), Wire(id="RADIO_TX", pins=["fc.RX6", "radio.TX"]),
            ],
            notes=["Motor numbers are the ones of ArduPilot. The arrow on the board shows forward."],
        ),
    )  # fmt: skip


def _ohm(d: Drive) -> float | None:
    v = _n(next((v for k, v in d.motor.specs.items() if "Resistance" in k), ""))
    return v / 1000 or None


def _idle(d: Drive) -> float | None:
    return _n(next((v for k, v in d.motor.specs.items() if k.startswith("Idle")), "")) or None


def settings(own: dict[str, float]) -> str:
    """For ArduPilot, from its own guide for a first tune. AutoTune does the rest."""
    from ..export import starting_tune

    p, _ = chosen(own)
    cells, hv = p.pack.cells, "HV" in p.pack.item.name
    rows: list[tuple[str, float, str]] = [
        ("FRAME_CLASS", 1, "quad"), ("FRAME_TYPE", default_db()[BOARD].s.frame_type, "motor order the board expects"),
        ("MOT_PWM_TYPE", 5, "DShot300. The motor controllers on this board only listen to digital signals"),
        *[(k, v, "") for k, v in starting_tune(p.drive.d / 25.4).items()],
        ("MOT_THST_HOVER", round(min(0.6, max(0.125, 1 / p.spare)), 2), "from its thrust and its weight with the load"),
        ("MOT_BAT_CURR_MAX", int(p.pack.amps), "A. Protects the battery"), ("BATT_MONITOR", 4, "analog voltage and current"),
        ("BATT_CAPACITY", round(p.pack.mah), ""), ("MOT_BAT_VOLT_MAX", round(cells * (4.35 if hv else 4.2), 2), ""),
        ("MOT_BAT_VOLT_MIN", round(cells * 3.3, 2), ""), ("BATT_LOW_VOLT", round(cells * 3.5, 2), "land soon"),
        ("SERIAL3_PROTOCOL", 5, "GPS"), ("SERIAL6_PROTOCOL", 23, "receiver"),
    ]  # fmt: skip
    out = ["# Drone for a load. Made by Bonkbuild. Load with propellers off, then calibrate the accelerometer, compass and radio.",
           "# Check motor order and spin direction one motor at a time before the first flight. Run AutoTune once it flies, without a load."]
    for name, v, why in rows:
        out += [f"# {why}"] * bool(why) + [f"{name},{v:g}"]
    return "\n".join(out) + "\n"
