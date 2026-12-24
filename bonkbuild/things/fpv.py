"""A small fast quadcopter that you fly through goggles, from parts of the big list: motor, propeller, battery, and the carbon plates that hold them.

Every pair of motor and propeller was measured by the maker of the motor. The plates are drawn anew for each set: the arms just long enough that no
propeller touches the body or the battery, and just as wide and thick as thrust and shaking ask for.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cache
from math import hypot, pi, sqrt
from typing import Any

from .. import physics as ph
from ..db import default_db
from ..library.item import Item
from .lift import BARE, BOARD, BOARD_A, BOARD_W, RADIO, ROOM, SHAKE, SLIP, Drive, Pack, _idle, _list, _n, _ohm, best, reach, turns
from .model import Air, Buy, Circuit, Device, Goal, Piece, Pin, Rotor, Shape, Size, Thing, Wire

EYES = Item("dji-o4-air-unit-pro", "DJI O4 Air Unit Pro", "camera", "DJI", {"Input voltage": "7.4-26.4 V", "Transmitter": "33.5 × 33.5 × 13 mm",
            "Camera": "25.55 × 20 × 23.3 mm"}, grams=32, usd=259, url="https://www.dji.com/o4-air-unit/specs", checked="2026-12-24")  # fmt: skip
EYES_W = 8.0  # what camera and transmitter take. DJI doesn't say, so this is a guess
ALLOW, SAG = 100.0, 0.03  # MPa in the arms, and how far they give at full thrust, as a share of their length
SOFT, STIFF = 30_000.0, 60_000.0  # MPa. Sellers of carbon plate say about the upper one, and a cheap plate may have half
GAP = 3.0  # mm between a propeller and whatever is beside it
HIGH = 30.0  # mm between the plates, a common length for the posts and enough for the camera
DENSE = 0.165  # Wh for each g. A pack that gives this much current isn't lighter, so a list that says so has a slip
TOP = 2.0  # mm, the upper plate
FRONT, SIDE, NOSE, BACK, TAIL = 30.0, 20.0, (62.0, 15.0), 30.0, (-68.0, 15.0)  # mm, half of the outline of the body
SMALL = 28.0  # g of screws, posts, wires, plug, straps and antennas. A guess


@cache
def props() -> tuple[Item, ...]:
    return tuple(i for id in ("thobby", "iflight") for i in _list(id) if i.kind == "propeller" and i.usd)


def _prop(name: str, d: float, pitch: float, n: float) -> Item | None:
    """The propeller that a bench test names, if someone in the list sells it."""
    for i in props():
        maker = "HQ" if i.name.startswith("iFlight HQ") else "GF" if "gemfan" in i.name.lower() else "T"
        its = "HQ" if name.startswith("HQ") else "GF" if name.startswith("GF") else "T"
        same = tuple(_n(i.specs.get(k)) for k in ("Diameter", "Pitch", "Blades")) == (d, pitch, n)
        if same and maker == its and (maker != "T" or name in i.name):
            each = i.grams or round(4.2 * (d / 5.1) ** 2.6, 1)  # those in the list weigh about that
            return replace(i, grams=each, usd=round(i.usd / 4, 2) if i.id.startswith("iflight") and i.usd else i.usd)
    return None


@cache
def drives() -> tuple[Drive, ...]:
    out = []
    for i in _list("thobby"):
        if i.kind != "bldc" or not (i.usd and i.grams and _stator(i)):
            continue
        for k, v in i.specs.items():
            m = re.fullmatch(r"Measured at ([\d.]+) V with (\S+), ([\d.]+)x([\d.]+)x(\d) in", k)
            rows = sorted((float(g), float(w), float(n)) for g, w, n in re.findall(r"(\d+) g for (\d+) W at (\d+) rpm", v))
            if not m or len(rows) < 4 or not (prop := _prop(m[2], float(m[3]), float(m[4]), float(m[5]))):
                continue
            if (cells := round(float(m[1]) / 4.1)) in (4, 6):
                out.append(Drive(i, prop, cells, float(m[1]), float(m[3]) * 25.4, float(m[4]) * 25.4, tuple((g, w) for g, w, _ in rows),
                                 _n(i.specs.get("KV")), tuple(n for *_, n in rows)))  # fmt: skip
    return tuple(out)


def _stator(i: Item) -> tuple[float, float] | None:
    """Across and high, mm. In 2207 it is the name."""
    m = re.search(r"([\d.]+) × ([\d.]+)", i.specs.get("Stator", ""))
    return (float(m[1]), float(m[2])) if m else None


def bell(i: Item) -> tuple[float, float]:
    """How wide and how high a motor is without its shaft. The makers' drawings show about that much around the stator."""
    d, h = _stator(i) or (22.0, 7.0)
    return i.size_mm[0] if i.size_mm else d + 5.6, h + 12.5


def holes(i: Item) -> float:
    """How far apart its screws are, across the corners of a square: 16 mm up to 25 mm of stator and 19 mm above, as in iFlight's list."""
    return 16.0 if (_stator(i) or (22.0, 0))[0] < 27 else 19.0


@dataclass(frozen=True, eq=False)
class Frame:
    far: float  # mm, from the middle to a motor
    wide: float  # of an arm
    thick: float
    grams: float
    slow: float  # how often a second an arm swings by itself, from the softest plate to the stiffest
    fast: float

    def shake(self, d: Drive, grams: float) -> float:
        """How much its arms make of the pull of an unbalanced propeller in hover, for the worst plate. Little damping, so it is left out."""
        n = turns(d, grams / 4)
        a, b = (1 - SLIP) * n / self.fast, (1 + SLIP) * n / self.slow
        return 99.0 if a <= 1 <= b else min(99.0, max(1 / abs(1 - r * r) for r in (a, b)))


@dataclass(frozen=True, eq=False)
class Plan:
    drive: Drive
    pack: Pack
    frame: Frame
    grams: float
    usd: float
    minutes: float  # hovering
    fast: float  # minutes at twice the thrust of hovering
    spare: float
    hover: float  # W
    shake: float


BODY = [(FRONT, SIDE), (-BACK, SIDE), TAIL, (TAIL[0], -TAIL[1]), (-BACK, -SIDE), (FRONT, -SIDE), (NOSE[0], -NOSE[1]), NOSE]


def _area(p: list[tuple[float, float]]) -> float:
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, [*p[1:], p[0]], strict=True))) / 2


def _off(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """How far a point is from the line between two others."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _far(d: float, pack: Pack) -> float:
    """From the middle to a motor, so that no propeller comes near another one, the body or the battery."""
    long, wide, _ = pack.size
    box = [(long / 2, wide / 2), (-long / 2, wide / 2), (-long / 2, -wide / 2), (long / 2, -wide / 2)]
    edges = [(a, b) for p in (BODY, box) for a, b in zip(p, [*p[1:], p[0]], strict=True)]
    far = reach(d)
    while any(min(_off((s * far / sqrt(2), far / sqrt(2)), a, b) for a, b in edges) < d / 2 + GAP for s in (1, -1)):
        far += 1
    return far


@cache
def _frames(d: Drive, far: float) -> tuple[Frame, ...]:
    """Every arm that holds this motor, the lightest frame first."""
    push, long, out = d.full()[0] / 1000 * 9.81, far - 26, []
    tip = (d.motor.grams or 0) + (d.prop.grams or 0) + 3
    small = d.d < 150  # a crash isn't worked out, so no arm is thinner or narrower than the ones that such frames usually have
    for thick in (5.0, 6.0, 8.0)[0 if small else 1 :]:
        for wide in (12.0, 13.0, 14.0, 16.0, 18.0, 20.0, 22.0)[0 if small else 2 :]:
            i = wide * thick**3 / 12
            if push * long * thick / 2 / i > ALLOW or push * long**2 / (3 * SOFT * i) > SAG:
                continue
            m = tip + 0.24 * 1.6e-3 * wide * thick * long
            slow, fast = (sqrt(3e6 * e * i / long**3 / m) / (2 * pi) for e in (SOFT, STIFF))
            pad = pi / 4 * (holes(d.motor) + 9) ** 2
            plate = _area(BODY) + 4 * (wide * (far - 26) + 0.75 * pad)
            out.append(Frame(far, wide, thick, 1.6e-3 * (plate * thick + 0.93 * _area(BODY) * TOP), slow, fast))
    return tuple(sorted(out, key=lambda f: f.grams))


ASKED = (("inch", 5.0), ("punch", 5.0), ("minutes", 6.0), ("extra", 0.0))
LIMITS = {"inch": (5.0, 8.0), "punch": (2.5, 9.0), "minutes": (3.0, 25.0), "extra": (0.0, 400.0)}


def plan(inch: float, punch: float, minutes: float, extra: float) -> Plan:
    """The cheapest set that is strong enough and flies long enough. If there is none, the one that comes closest."""
    asked = (round(inch, 2), round(punch, 2), round(minutes, 2), round(extra))
    fit, got = _plan(*asked, ROOM)
    return got if fit else _plan(*asked, BARE)[1]


def _lasts(p: Pack, watts: float) -> float:
    """Minutes."""
    hours = p.wh * ph.USABLE / watts
    return 60 * (hours**ph.PEUKERT if hours < 1 else hours)


@cache
def _plan(inch: float, punch: float, minutes: float, extra: float, room: float) -> tuple[bool, Plan]:
    db, fit, near = default_db(), None, None
    fixed = db[BOARD].mass_g + db[RADIO].mass_g + (EYES.grams or 0) + 9 + SMALL + extra
    cash = db[BOARD].price_usd + db[RADIO].price_usd + (EYES.usd or 0) + 14
    some = [d for d in drives() if d.full()[1] <= BOARD_A]
    if not some:
        raise ValueError("nobody in the parts list measured a motor that this board can feed")
    off = max(0.55, min(abs(d.d / 25.4 - inch) for d in some))  # the closest one, for a size that nobody has
    some = [d for d in some if abs(d.d / 25.4 - inch) <= off]
    for d in some:
        full, amps = d.full()
        for p in best(d.cells):
            assert p.item.grams and p.item.usd and d.motor.grams and d.motor.usd and d.prop.grams and d.prop.usd
            if p.mah > 5500 or p.plug not in ("XT30", "XT60") or p.wh / p.item.grams > DENSE:
                continue
            least = fixed + p.item.grams + 4 * (d.motor.grams + d.prop.grams)
            usd = cash + 4 * (d.motor.usd + d.prop.usd) + p.item.usd
            if fit and usd >= fit.usd:
                continue
            f = min(_frames(d, _far(d.d, p)), key=lambda f: (f.shake(d, least + f.grams) > SHAKE, f.grams), default=None)
            if not f:
                continue
            g, volts = least + f.grams, p.cells * ph.V_LOADED["LiPo"]
            most = d.gives((p.amps - 1) * volts / 4) if 4 * amps > p.amps - 1 else full
            hover, hard = (4 * d.watts(k * g / 4) * 1.04 + BOARD_W + EYES_W for k in (1, 2))
            got = Plan(d, p, f, g, usd + 1.6e-6 * 250 * f.grams / 1.6e-3, _lasts(p, hover), _lasts(p, hard), 4 * min(full, most) / g, hover, f.shake(d, g))
            parts = min(1.0, got.spare / (room * punch)), min(1.0, got.minutes / (room * minutes)), float(got.shake <= SHAKE)
            if min(parts) == 1 and (not fit or got.usd < fit.usd):
                fit = got
            close = sum(x == 1 for x in parts), sum(parts), -got.usd  # one thing that falls short is easier to give up than two
            if near is None or close > near[0]:
                near = close, got
    if not near:
        raise ValueError(f"no motor and battery in the parts list fit together for {inch:g} inch")
    return fit is not None, fit or near[1]


def chosen(own: dict[str, float]) -> tuple[Plan, dict[str, float]]:
    """The plan for what the user set, and those numbers."""
    q = {k: min(max(own.get(k, v), LIMITS[k][0]), LIMITS[k][1]) for k, v in ASKED}
    return plan(q["inch"], q["punch"], q["minutes"], q["extra"]), q


def thing(own: dict[str, float]) -> Thing:
    p, q = chosen(own)
    d, f, bat, db = p.drive, p.frame, p.pack.size, default_db()
    (md, mh), full, volts = bell(d.motor), d.full(), p.pack.cells * ph.V_LOADED["LiPo"]
    fc, radio, square, low = db[BOARD], db[RADIO], holes(d.motor), 22.0
    floor = low + f.thick  # the top of the main plate
    lid = floor + HIGH  # the underside of the upper plate
    N = lambda v: float(round(v, 2))  # noqa: E731
    m = N(f.far / sqrt(2))
    around = [(m, m), (-m, m), (-m, -m), (m, -m)]

    def bought(id: str, label: str, i: Any, shapes: list[Shape], at: list, look: str, note: str = "", **kw: Any) -> Piece:
        known = isinstance(i, Item)
        its = {"part": i.id, "url": i.url if known else str(i.vendor_url), "grams": i.grams if known else i.mass_g, "usd": i.usd if known else i.price_usd}
        return Piece(id=id, label=label, make="buy", shapes=shapes, at=at, look=look, note=f"{i.name}. {note}".strip(), **(its | kw))  # type: ignore[arg-type]

    def hole(x: float, y: float, d_: float, h: float, **kw: Any) -> Shape:
        return Shape(do="cut", kind="cylinder", d=d_, h=h + 2, at=(N(x), N(y), -1), **kw)

    r = square / 2  # its screws sit on the arm's line and across it
    four = [hole((f.far + a * r) / sqrt(2) - b * r / sqrt(2), (f.far + a * r) / sqrt(2) + b * r / sqrt(2), 3.3, f.thick, n=4, ring=True)
            for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]  # fmt: skip
    posts = [(24.0, 16.0), (-60.0, 10.0)]
    body = lambda h: Shape(kind="outline", points=BODY, h=h, round=4)  # noqa: E731
    stands = [hole(x, y, 3.3, 8, mirror="y") for x, y in posts]
    straps = [Shape(do="cut", kind="box", size=(21, 3.2, TOP + 2), at=(x, y, -1), mirror="y") for x, y in ((-2.0, 15.5), (-34.0, 14.5))]
    cage = [Shape(kind="box", size=(34, 26, 3), at=(0, 0, 0)), Shape(kind="box", size=(24, 3, HIGH - 0.4), at=(5, 11.5, 0), mirror="y"),
            Shape(do="cut", kind="cylinder", d=3.3, h=5, at=(-13.5, 8, -1), mirror="y"),
            Shape(do="cut", kind="cylinder", d=2.3, h=40, at=(6, 20, 15), turn=(90, 0, 0))]  # fmt: skip
    kv, inches = f"{d.kv:.0f} KV", d.d / 25.4
    model = re.sub(r"^T-Motor | brushless motor.*", "", d.motor.name)
    plate = f"Have it milled from a plate of {f.thick:g} mm, by a shop that cuts carbon for drones. Break the sharp edges with sandpaper under water. "
    pieces = [
        Piece(id="main", label="Main plate with the arms", make="cut", material="carbon", at=[(0, 0, low, 0, 0, 0)],
              shapes=[body(f.thick), *[Shape(kind="box", size=(2 * f.far, f.wide, f.thick), turn=(0, 0, a)) for a in (45, -45)],
                      Shape(kind="cylinder", d=square + 9, h=f.thick, at=(m, m, 0), n=4, ring=True), hole(m, m, 8, f.thick, n=4, ring=True), *four,
                      hole(12.75, 12.75, 2.3, f.thick, n=4, ring=True), *stands, hole(30.5, 8, 3.3, f.thick, mirror="y")],
              note=plate + f"Its motor holes are for {square:g} × {square:g} mm, usual for this size. Measure your motor before you order it."),
        Piece(id="lid", label="Upper plate", make="cut", material="carbon", at=[(0, 0, lid, 0, 0, 0)], shapes=[body(TOP), *stands, *straps],
              note=f"Carbon of {TOP:g} mm. The straps of the battery go through its slots."),
        Piece(id="cage", label="Holder for the camera", material="petg", at=[(44, 0, floor, 0, 0, 0)], shapes=cage,
              note="Tilt the camera up 20 to 30 degrees before you tighten its screws. The faster you fly, the more."),
        Piece(id="post", label=f"Post M3 × {HIGH:.0f} mm", make="buy", grams=1.0, usd=0.6, look="metal", shapes=[Shape(kind="cylinder", d=5, h=HIGH)],
              at=[(x, s * y, floor, 0, 0, 0) for x, y in posts for s in (1, -1)], note="Aluminium, with a thread at both ends."),
        bought("motor", "Motor", d.motor, [Shape(kind="cylinder", d=N(md), h=N(mh))], [(x, y, floor, 0, 0, 0) for x, y in around], "black", f"Take {kv}."),
        bought("prop", "Propeller", d.prop, [Shape(kind="cylinder", d=N(d.d), h=7)], [(x, y, N(floor + mh), 0, 0, 0) for x, y in around], "gray",
               "Two turn left and two turn right. The disc is the room it sweeps. Buy more bags, they break."),
        bought("battery", "Battery", p.pack.item, [Shape(kind="box", size=bat, round=3)], [(0, 0, lid + TOP, 0, 0, 0)], "blue"),
        bought("fc", "Flight controller with motor controllers", fc, [Shape(kind="box", size=(36, 36, 8))], [(0, 0, floor, 0, 0, 0)], "green",
               "On its rubber dampers, arrow forward."),
        bought("video", "Video transmitter", EYES, [Shape(kind="box", size=(33.5, 26, 13))], [(-39, 0, floor, 0, 0, 0)], "black",
               "It comes with the camera, and the weight of both is counted here. It gets hot without wind."),
        Piece(id="camera", label="Camera", make="buy", grams=0, usd=0, look="black", shapes=[Shape(kind="box", size=(23, 20, 23))],
              at=[(49, 0, floor + 3, 0, 0, 0)], note="Part of the video transmitter."),
        bought("radio", "Receiver", radio, [Shape(kind="box", size=(10, 10, 3))], [(0, 0, floor + 8, 0, 0, 0)], "black", "In shrink tube, on foam tape."),
        Piece(id="small", label="Screws, wires, plug, straps and antennas", make="buy", grams=SMALL, usd=14, look="red", at=[(-64, 0, floor, 0, 0, 0)],
              shapes=[Shape(kind="box", size=(8, 14, 8), round=2)], note="Together, as we guess them. Drawn as the plug."),
    ]  # fmt: skip
    if q["extra"] > 0:
        pieces.append(Piece(id="more", label="What it carries", make="buy", grams="extra", usd=0, look="orange", at=[(0, 0, N(lid + TOP + bat[2]), 0, 0, 0)],
                            shapes=[Shape(kind="box", size=(50, 36, 30), round=3)], note="Such as an action camera, strapped on the battery."))  # fmt: skip
    share = f"({N(p.grams)} / all_grams)"
    most = min(full[1], (p.pack.amps - 1) / 4)
    lifts = 4 * min(full[0], d.gives(most * volts))
    i = f.wide * f.thick**3 / 12
    stress = full[0] / 1000 * 9.81 * (f.far - 26) * f.thick / 2 / i
    hz = turns(d, p.grams / 4)
    volt = lambda per: round(p.pack.cells * per, 1)  # noqa: E731
    return Thing(
        name="FPV drone",
        about=f"A quadcopter that you fly through goggles, with {inches:.2g} inch propellers. Motors of T-Motor ({model}, {kv}), a {p.pack.cells}S battery "
              f"with {p.pack.mah / 1000:g} Ah, and a frame of two carbon plates that is drawn for them. "
              "It is the cheapest set in the parts list that is as strong as you asked and flies long enough.",
        sizes=[
            Size(id="inch", label="Propellers", value=5.0, min=LIMITS["inch"][0], max=LIMITS["inch"][1], unit="in", only=[5, 7, 8],
                 why="5 is the usual size for racing and tricks. 7 flies longer and further, and turns more slowly."),
            Size(id="punch", label="Thrust over weight", value=5.0, min=LIMITS["punch"][0], max=LIMITS["punch"][1], unit="times",
                 why="For tricks and racing 5 or more. For calm flying 3 is enough. More takes stronger motors and a stronger battery."),
            Size(id="minutes", label="Hovers for", value=6.0, min=LIMITS["minutes"][0], max=LIMITS["minutes"][1], unit="min",
                 why="Down to the last 15 % of the battery. Flown hard it is much less."),
            Size(id="extra", label="Carries", value=0.0, min=LIMITS["extra"][0], max=LIMITS["extra"][1], unit="g", why="An action camera weighs 35 to 160 g."),
            Size(id="span", label="From motor to motor, across", value=2 * f.far, result=True, why="Just so far that no propeller touches body or battery."),
            Size(id="hover", label="Power to hover", value=round(p.hover), unit="W", result=True, why="From the maker's measurements, with 8 W for the video."),
            Size(id="hard", label="Minutes at twice that thrust", value=round(p.fast, 1), unit="min", result=True, why="Closer to how such a drone is flown."),
            Size(id="amps", label="Current of one motor at full power", value=round(most, 1), unit="A", result=True,
                 why=f"The controllers on the board take {BOARD_A:.0f} A each."),
        ],
        pieces=pieces,
        goals=[
            Goal(label="Hovering time", value=f"{N(p.minutes)} * {share}^1.55", at_least="minutes", unit="min",
                 why=f"Hovering takes about {p.hover:.0f} W. The maker measured this motor with this propeller."),
            Goal(label="Thrust", value=f"{N(lifts)} / all_grams", at_least="punch", unit="times",
                 why=f"Its motors lift {lifts / 1000:.1f} kg at full power, on a battery that is half empty"
                     + (", which can't give more than that." if most < full[1] else ".")),
            Goal(label="Arms at full power", value=N(stress), at_most=ALLOW, unit="MPa",
                 why="Carbon plate breaks at several times that. A crash is another matter."),
            Goal(label="Shaking of the arms", value=N(p.shake), at_most=SHAKE, unit="times",
                 why=f"No propeller is perfectly balanced. In hover it pulls at its arm {hz:.0f} times a second. An arm swings by itself {f.slow:.0f} to "
                     f"{f.fast:.0f} times a second, depending on the plate. The closer the two, the more it makes of that pull."),
        ],
        buy=[
            Buy(name=f"Screw M3 × {f.thick + 4:.0f} mm, 12.9", n=16, why="For the motors. They must not touch the windings, so check each one."),
            Buy(name="Screw M3 × 6 mm", n=4, why="Upper plate."), Buy(name=f"Screw M3 × {f.thick + 5:.0f} mm", n=4, why="Posts, from below."),
            Buy(name=f"Screw M3 × {f.thick + 7:.0f} mm with lock nut", n=2, why="Holder for the camera."),
            Buy(name=f"Screw M2 × {f.thick + 10:.0f} mm with nut", n=4, why="Board on its dampers."), Buy(name="Screw M2 × 5 mm", n=2, why="Camera."),
            Buy(name="Battery strap 20 × 220 mm", n=2), Buy(name="Goggles for DJI O4", why="DJI's Goggles 3 or N3."),
            Buy(name="ELRS remote control 2.4 GHz"), Buy(name=f"LiPo charger for {p.pack.cells}S"),
            Buy(name=f"Plug {p.pack.plug} with 14 AWG wire", why="And a capacitor of 35 V and 470 to 1000 µF across it, which protects the board."),
        ],
        steps=[
            "Have the two plates milled, sand their edges under water, and print the holder for the camera.",
            "Put the board on its dampers. Solder plug and capacitor first, then the motors. Check for a short circuit with a meter.",
            "Plug the video transmitter into the board's own six-pin plug for it, which gives it 12 V. Put its antennas on before it gets power, or it breaks.",
            "Put the receiver on the plug with RX6 and TX6, and bind it to your remote control.",
            "Screw on motors, posts and camera, with a drop of medium thread lock on each screw in metal.",
            "Load ArduPilot Copter and ardupilot.param, which is with these files. Most pilots of such drones take Betaflight, which also runs on this board. "
            "Then set it up in its own app.",
            "Without propellers: test the order of the motors and which way each turns, the remote control, and that it stops when you switch the remote off.",
            "Set the way back or the landing for a lost signal. Set the alarm for the battery at 3.5 V for each cell.",
            "Propellers on. First flight over grass, in a mode that levels itself, away from people.",
        ],
        care=[
            f"Propellers of {inches:.2g} inch cut to the bone. Take them off for everything on the table.",
            f"It weighs about {p.grams:.0f} g. Over 250 g you have to register it, and with goggles most countries want someone beside you who watches it.",
            "Charge the battery outdoors or on stone, never alone, and don't use a pack that is swollen or dented from a crash.",
            "Wear a mask when you sand carbon. Its dust is bad for lungs.",
        ],
        air=Air(rotors=[Rotor(piece="prop", motor="motor", d=N(d.d), pitch=N(d.pitch), blades=_n(d.prop.specs.get("Blades")) or 3, volts=N(volts), kv=d.kv,
                              ohm=_ohm(d), idle=_idle(d), amps=BOARD_A)]),
        circuit=Circuit(
            devices=[
                Device(id="battery", label="Battery", part=p.pack.item.id, does="Power for everything.",
                       pins=[Pin(name="+", does="power_out", low=volt(3.4), high=volt(4.35 if "HV" in p.pack.item.name else 4.2), ma=1000 * p.pack.amps),
                             Pin(name="-", does="ground")]),
                Device(id="fc", label="Flight controller", part=fc.id, does="Flies it, with a motor controller for each motor on the same board.",
                       pins=[Pin(name="BAT", does="power_in", low=10, high=27, ma=round(4000 * most + 900)), Pin(name="GND", does="ground"),
                             *[Pin(name=f"M{i}", does="out") for i in (1, 2, 3, 4)], Pin(name="5V", does="power_out", low=5, high=5, ma=2000),
                             Pin(name="12V", does="power_out", low=12, high=12, ma=2000), Pin(name="TX2", does="out"), Pin(name="RX2", does="in"),
                             Pin(name="TX6", does="out"), Pin(name="RX6", does="in")]),
                *[Device(id=f"m{i}", label=f"Motor {i}, {where}", part=d.motor.id, pins=[Pin(name="wires", does="in")]) for i, where in
                  ((1, "front right"), (2, "back left"), (3, "front left"), (4, "back right"))],
                Device(id="video", label="Video transmitter with camera", part=EYES.id, does="Sends what the camera sees to the goggles.",
                       pins=[Pin(name="VCC", does="power_in", low=7.4, high=26.4, ma=1000), Pin(name="GND", does="ground"), Pin(name="TX", does="out"),
                             Pin(name="RX", does="in")]),
                Device(id="radio", label="Receiver", part=radio.id, does="Hears the remote control.",
                       pins=[Pin(name="5V", does="power_in", low=4.5, high=5.5, ma=100), Pin(name="GND", does="ground"), Pin(name="TX", does="out"),
                             Pin(name="RX", does="in")]),
            ],
            wires=[
                Wire(id="BAT", pins=["battery.+", "fc.BAT"], note="14 AWG or thicker, short, with the capacitor right at the board."),
                Wire(id="GND", pins=["battery.-", "fc.GND", "video.GND", "radio.GND"], note="From the battery as thick as the plus wire."),
                *[Wire(id=f"MOTOR_{i}", pins=[f"fc.M{i}", f"m{i}.wires"], note="Three wires in any order.") for i in (1, 2, 3, 4)],
                Wire(id="V12", pins=["fc.12V", "video.VCC"], note="In the six-pin plug for the video."), Wire(id="V5", pins=["fc.5V", "radio.5V"]),
                Wire(id="VIDEO_RX", pins=["fc.TX2", "video.RX"]), Wire(id="VIDEO_TX", pins=["fc.RX2", "video.TX"]),
                Wire(id="RADIO_RX", pins=["fc.TX6", "radio.RX"]), Wire(id="RADIO_TX", pins=["fc.RX6", "radio.TX"]),
            ],
            notes=["Motor numbers are the ones of ArduPilot. Betaflight counts them in another order.", "The writing on a propeller faces up."],
        ),
    )  # fmt: skip


def settings(own: dict[str, float]) -> str:
    """For ArduPilot, from its own guide for a first tune."""
    from ..export import starting_tune

    p, _ = chosen(own)
    cells, hv = p.pack.cells, "HV" in p.pack.item.name
    rows: list[tuple[str, float, str]] = [
        ("FRAME_CLASS", 1, "quad"), ("FRAME_TYPE", default_db()[BOARD].s.frame_type, "motor order the board expects"),
        ("MOT_PWM_TYPE", 6, "DShot600"), *[(k, v, "") for k, v in starting_tune(p.drive.d / 25.4).items()],
        ("MOT_THST_HOVER", round(min(0.6, max(0.125, 1 / p.spare)), 2), "from its thrust and its weight"),
        ("MOT_BAT_CURR_MAX", int(p.pack.amps), "A. Protects the battery"), ("BATT_MONITOR", 4, "analog voltage and current"),
        ("BATT_CAPACITY", round(p.pack.mah), ""), ("MOT_BAT_VOLT_MAX", round(cells * (4.35 if hv else 4.2), 2), ""),
        ("MOT_BAT_VOLT_MIN", round(cells * 3.3, 2), ""), ("BATT_LOW_VOLT", round(cells * 3.5, 2), "land soon"),
        ("SERIAL2_PROTOCOL", 42, "video, DisplayPort"), ("OSD_TYPE", 5, "shows battery and warnings in the goggles"),
        ("SERIAL6_PROTOCOL", 23, "receiver"), ("FLTMODE1", 0, "Stabilize"), ("FLTMODE6", 1, "Acro, for later"),
    ]  # fmt: skip
    out = ["# FPV drone. Made by Bonkbuild. Load with propellers off, then calibrate the accelerometer and the radio.",
           "# Check motor order and spin direction one motor at a time before the first flight. It has no GPS, so it can't come back by itself."]
    for name, v, why in rows:
        out += [f"# {why}"] * bool(why) + [f"{name},{v:g}"]
    return "\n".join(out) + "\n"
