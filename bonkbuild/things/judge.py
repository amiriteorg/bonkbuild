"""Does it hold, stand, print and fit? The same questions for a ready thing, for a changed one and for one a language model drew.

Strength: the thing is sliced along the way from where it is held to where the weight is. Every slice has a bending moment (weight times
distance) and a shape that resists it. The worst slice decides. That is beam theory: it doesn't see sharp corners, screws that tear out or impact.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import combinations
from math import atan2, cos, degrees, hypot, inf, radians, sin, tan
from typing import Any

from ..schemas import Check, Status
from . import air, deep, ground, heat, joins, kernel, moves, posts, ready, water
from .draw import Draw, Made
from .kernel import Poly, Tri
from .model import Join, Load, Thing, Wish
from .sums import say, value


@dataclass(frozen=True)
class Stuff:
    """A material. These are our figures, on the careful side, and docs/THINGS.md says why."""

    name: str
    density: float  # g per mm³
    along: float  # MPa we load it with, along printed lines or the grain
    across: float  # MPa where printed layers are pulled apart
    stiff: float  # MPa
    usd: float  # per mm³
    color: str


PLA_KG, STEEL_KG, ALU_KG, CARBON_KG = 20.0, 4.0, 12.0, 250.0  # dollars, roughly, for small amounts
STUFF = {
    "pla": Stuff("PLA", 1.24e-3, 15, 8, 1400, 1.24e-6 * PLA_KG, "pla_white"),
    "petg": Stuff("PETG", 1.27e-3, 13, 7, 1000, 1.27e-6 * PLA_KG, "pla_white"),
    "plywood": Stuff("Plywood", 0.65e-3, 10, 10, 6000, 2.0e-6, "plywood"),
    "pine": Stuff("Pine", 0.5e-3, 8, 8, 8000, 1.0e-6, "pine"),
    "steel": Stuff("Steel", 7.85e-3, 120, 120, 210000, 7.85e-6 * STEEL_KG, "steel"),  # S235 gives way at 235 MPa
    "aluminium": Stuff("Aluminium", 2.7e-3, 60, 60, 70000, 2.7e-6 * ALU_KG, "alu"),  # 6060 T5 gives way at 120 MPa
    "carbon": Stuff("Carbon fibre", 1.6e-3, 100, 100, 30000, 1.6e-6 * CARBON_KG, "carbon"),  # sellers say 400 to 650 MPa and 28 to 64 GPa, along the tube
}
METAL = {"steel", "aluminium"}
WALL, FILL, FLOW = 1.2, 0.25, 8.0  # printed walls in mm, how full the inside is, mm³ per second
CREEP = 0.67  # of what we allow. Above that a printed part gets a warning, because plastic gives way slowly under a load that stays
THIN = 0.8  # mm: two lines of a usual nozzle
BRIDGE = 12.0  # mm that a printer spans in the air
SHEET = (2440.0, 1220.0)
KERF = 4.0
SITS = 60.0  # mm from the edge, where EN 1022 puts someone's weight on a chair
NUDGE = 20.0  # N outward at the same time, from the same test
TALL, HEAVY = 686.0, 10.0  # mm and kg. Furniture from there up can hurt a child when it falls. The height is from ASTM F2057, the weight is ours
PUSH, REACH = 44.5, 1422.0  # N at the top, but no higher than this many mm: the push that ASTM F2057 uses on a chest of drawers
BAR, SHORT, PLANK = 6000.0, 2000.0, 4000.0  # mm, the lengths that metal, carbon and pine are sold in
WIDE = 250.0  # mm. Wider pine is glued from strips and sold as a panel
Line2 = tuple[float, float]


@dataclass
class Beam:
    load: Load
    newton: float
    arm: float
    stress: float  # as a share of what we allow
    mpa: float
    at: float  # mm from where it is held
    bend: float  # mm
    where: str
    plastic: bool = False  # it is printed, so it creeps
    metal: bool = False
    pull: float | None = None  # N per screw


@dataclass
class Clash:
    """Two pieces in the same place: which copy of which, the box they share, and where each has its middle."""

    mm3: float
    a: str
    copy_a: int
    b: str
    copy_b: int
    box: tuple[float, ...]
    middle_a: tuple[float, ...]
    middle_b: tuple[float, ...]


@dataclass
class Work:
    """Everything worked out, in plain Python, so the geometry engine can let go of it."""

    thing: Thing
    numbers: dict[str, float]
    made: list[Made]
    checks: list[Check]
    totals: dict[str, float]
    beams: list[Beam]
    views: dict[str, list[tuple[str, list[Poly]]]] = field(default_factory=dict)  # front, side, top: outline of each piece
    flats: dict[str, list[Poly]] = field(default_factory=dict)  # outline of each board
    placed: list[tuple[str, str, Tri]] = field(default_factory=list)  # piece, label, mesh in place
    clashes: list[Clash] = field(default_factory=list)
    moves: list[moves.Motion] = field(default_factory=list)

    @property
    def words(self) -> dict[str, float]:
        """What a text may name in braces: the sizes, and what the whole thing comes to."""
        return self.numbers | {f"all_{k}": v for k, v in self.totals.items()}


def _check(out: list[Check], id: str, group: str, label: str, status: Status, detail: str, **kw: Any) -> None:
    out.append(Check(id=id, group=group, label=label, status=status, detail=detail, **kw))  # type: ignore[arg-type]


def grams(m: Made, known: dict[str, float]) -> float:
    if m.piece.make in ("buy", "board"):
        return value(m.piece.grams, known) if m.piece.grams is not None else 0.0
    return used(m) * STUFF[m.piece.material].density


def used(m: Made) -> float:
    """mm³ of material that goes in."""
    v = kernel.volume(m.mesh)[0]
    if m.piece.make != "print" or m.full:
        return v
    skin = min(v, kernel.area(m.mesh) * WALL)
    return skin + (v - skin) * FILL


def usd(m: Made, known: dict[str, float]) -> float:
    if m.piece.make in ("buy", "board"):
        return value(m.piece.usd, known) if m.piece.usd is not None else 0.0
    if m.piece.make == "saw" and m.piece.usd is not None:
        return value(m.piece.usd, known) * max(m.size) / 1000
    return used(m) * STUFF[m.piece.material].usd


@lru_cache(maxsize=32)
def _work(text: str) -> Work:
    wish = Wish.model_validate_json(text)
    d = Draw(ready.thing_of(wish), wish.own)
    try:
        return _judge(d, wish)
    finally:
        d.k.done()


def work(wish: Wish) -> Work:
    return _work(wish.model_dump_json())


def _judge(d: Draw, wish: Wish) -> Work:
    thing, known, k, checks = d.thing, d.known, d.k, []
    made = d.all()
    if not made:
        raise ValueError("nothing is left of it")
    if thing.water and thing.water.depth is not None:  # a hollow in its walls would let the water crush them
        for m in made:
            m.full = m.piece.make == "print" and m.piece.id in thing.water.hull
    body = [m for m in made if not m.piece.apart]
    if not body:
        raise ValueError("every piece is `apart`, so nothing is left of the thing itself")
    everything = [s for m in body for s, _ in m.placed]
    lo, hi = zip(*[(b[:3], b[3:]) for b in map(k.bounds, everything)], strict=True)
    box = tuple(max(h[i] for h in hi) - min(q[i] for q in lo) for i in range(3))
    _aside(k, [m for m in made if m.piece.apart], [min(q[i] for q in lo) for i in range(3)])
    totals = {"grams": sum(grams(m, known) * len(m.placed) for m in body), "usd": sum(usd(m, known) * len(m.placed) for m in made),
              "long": box[0], "wide": box[1], "high": box[2]}  # fmt: skip
    hours = sum(used(m) * len(m.placed) for m in made if m.piece.make == "print") / FLOW / 3600
    totals["hours"] = hours

    if thing.water and thing.water.depth is not None:
        totals |= {"draft": box[2], "deck": 0.0} | _dives(checks, d, body)
    elif thing.water:
        f = _floats(checks, d, body)  # what sinks has no draft. Its sums still have to work, and "Floats" says what is wrong
        totals |= {"draft": f.draft, "deck": f.deck, "gm": f.gm, "back": f.back, "drag": f.drag(value(thing.water.speed or 0, known))} if f else {
            "draft": box[2], "deck": 0.0, "gm": 0.0, "back": 0.0, "drag": 1000.0}  # fmt: skip
        totals["lift"] = 0.0
    if thing.air:
        totals |= _flies(checks, d, body)
    if thing.ground:
        totals |= _drives(checks, d, body)
    if thing.heat:
        totals |= _warms(checks, d, body)
    whole = known | {f"all_{q}": v for q, v in totals.items()}
    for i, g in enumerate(thing.goals):
        _goal(checks, i, g, whole, yours(thing, g), g.value in {s.id for s in thing.sizes if not s.result})
    placed = [(m, i, s, k.tris(s)) for m in made for i, (s, _) in enumerate(m.placed)]
    _whole(checks, k, made)
    _printer(checks, k, made, wish)
    _boards(checks, made)
    _bars(checks, made)
    clashes = _together(checks, k, placed)
    motions = moves.moved(k, thing, known, made, {m.piece.id: grams(m, known) for m in made})
    for i, q in enumerate(motions):
        _moves(checks, i, q)
    beams = []
    for i, q in enumerate(thing.loads):
        if beam := _beam(d, q, made):
            beams.append(beam)
            _holds(checks, i, beam, q, known)
    if thing.stands:
        _stands(checks, [p for p in placed if not p[0].piece.apart], thing, d, known)
        _legs(checks, d, body, totals["grams"])
    _joins(checks, d)
    for i, c in enumerate(thing.care):
        _check(checks, f"care_{i}", "mission", "Safety", "WARN", say(c, whole))

    out = Work(thing, known, made, checks, totals, beams, clashes=clashes, moves=motions)
    out.placed = [(m.piece.id, m.piece.label + (f" {i + 1}" if len(m.placed) > 1 else ""), t) for m, i, _, t in placed]
    for name, turn in (("front", (-90, 0, 0)), ("side", (-90, -90, 0)), ("top", (0, 0, 0))):
        out.views[name] = [(m.piece.id, k.shadow(k.put(s, turn, (0, 0, 0)) if any(turn) else s)) for m, _, s, _ in placed if not m.piece.apart]
    for m in made:
        if m.piece.make in ("cut", "board"):
            b = k.bounds(m.solid)
            out.flats[m.piece.id] = k.polys(k.slice(m.solid, (b[2] + b[5]) / 2))
        m.solid, m.placed = None, [(None, q) for _, q in m.placed]
    return out


def yours(thing: Thing, g: Any) -> bool:
    """Whether the user named this limit, or whoever drew it did. What is ready-made has no requests, and its limits are the user's own."""
    if not thing.asks:
        return True
    sums = any(isinstance(x, str) for x in (g.at_least, g.at_most))  # which nobody can compare with what was said
    return any(re.search(r"\d", a.words) and (sums and a.by.lower() == g.label.lower() or _named(a.words, g)) for a in thing.asks if not a.expert)


TIMES = (1, 10, 100, 1000, 0.1, 0.01, 0.001, 60, 1 / 60, 25.4, 2.54, 304.8, 30.48, 0.4536, 453.6)  # from the units people use to those of the drawing


def heard(words: str, v: float) -> bool:
    """Whether somebody named this number, in whatever unit."""
    return any(abs(v - float(n.replace(",", ".")) * k) <= 0.01 * abs(v) for n in re.findall(r"\d+(?:[.,]\d+)?", words) for k in TIMES)


def _named(words: str, g: Any) -> bool:
    return any(isinstance(x, (int, float)) and heard(words, x) for x in (g.at_least, g.at_most))


def _goal(out: list[Check], i: int, g: Any, known: dict[str, float], asked: bool = True, given: bool = False) -> None:
    """`given`: it is a size that somebody set, not a sum that can be a little off."""
    v, why = value(g.value, known), say(g.why, known)
    least, most = (None if x is None else value(x, known) for x in (g.at_least, g.at_most))
    ok = (least is None or v >= least * 0.999) and (most is None or v <= most * 1.001)
    if not ok and g.target:
        text = f"{_n(v)}{f' {g.unit}' if g.unit else ''}. Our own target was {_n(most if least is None else least)}. {why}".strip()
        return _check(out, f"goal_{i}", "mission", g.label, "WARN", text, value=round(v, 3), unit=g.unit)
    near = ok and not given and (least is not None and v < least * 1.1 or most is not None and v > most * 0.95)
    limit = least if least is not None and v < least else most if most is not None else least
    want = " and ".join(x for x in (least is not None and f"at least {_n(least)}", most is not None and f"at most {_n(most)}") if x)
    unit, want = f" {g.unit}" if g.unit else "", f"{'you want' if asked else 'it should be'} {want}"
    _check(out, f"goal_{i}", "mission", g.label, "PASS" if ok and not near else "WARN" if ok else "FAIL",
           f"{_n(v)}{unit}, and {want}{unit}. {why}{' That is close, and sums like this one are never exact.' if near else ''}".strip(),
           value=round(v, 3), limit=round(limit or 0, 3), unit=g.unit, requirement=f"goal:{i}")  # fmt: skip


def _n(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}"


def _near(v: float) -> str:
    """Two digits, and 190 instead of 1.9e+02."""
    return f"{float(f'{v:.2g}'):g}"


def _kg(g: float) -> str:
    return f"{g / 1000:.3g} kg" if g >= 1000 else f"{g:.0f} g"


def _whole(out: list[Check], k: Any, made: list[Made]) -> None:
    for m in made:
        if m.piece.make in ("print", "cut", "saw") and (n := k.pieces(m.solid)) > 1:
            _check(out, f"whole_{m.piece.id}", "mechanical", f"{m.piece.label} in one piece", "FAIL",
                   f"It falls apart into {n} loose parts. Some shape doesn't touch the rest.")


def _printer(out: list[Check], k: Any, made: list[Made], wish: Wish) -> None:
    prints = [m for m in made if m.piece.make == "print"]
    if not prints:
        return
    bed = wish.printer_mm
    big = [m for m in prints if m.size[2] > bed[2] or max(m.size[:2]) > max(bed[:2]) or min(m.size[:2]) > min(bed[:2])]
    if big:
        m = big[0]
        over = sum(max(0.0, a - b) for a, b in zip((*sorted(m.size[:2]), m.size[2]), (*sorted(bed[:2]), bed[2]), strict=True))
        _check(out, "bed", "mechanical", "Fits the printer", "FAIL",
               f"{m.piece.label} is {_mm(m.size)}. We count on a printer for {_mm(bed)}, so make it smaller or set your own printer's size.",
               value=round(over, 1), limit=0, unit="mm")
    else:
        m = max(prints, key=lambda m: max(m.size))
        _check(out, "bed", "mechanical", "Fits the printer", "PASS", f"The largest piece is {_mm(m.size)}. We count on a printer for {_mm(bed)}.")
    thin = [(m, at) for m in prints if (at := _thin(k, m)) is not None]
    if thin:
        m, at = thin[0]
        _check(out, "thin", "mechanical", "Walls", "WARN",
               f"{m.piece.label} is thinner than {THIN} mm somewhere{at}. A usual nozzle leaves that out or prints it weak.")
    else:
        _check(out, "thin", "mechanical", "Walls", "PASS", f"Nothing is thinner than {THIN} mm, so a usual 0.4 mm nozzle prints all of it.")
    over = [(m, a) for m in prints if (a := _over(k, m)) > 10]
    if over:
        names = " and ".join(m.piece.label.lower() for m, _ in over[:3])
        _check(out, "over", "mechanical", "Supports", "WARN", f"Turn supports on for the {names}. Part of it hangs over nothing while it prints.")
    else:
        _check(out, "over", "mechanical", "Supports", "PASS", "It prints without supports, lying the way the file has it.")
    if tall := [m for m in prints if m.size[2] > 5 * max(1.0, min(m.size[:2]))]:
        _check(out, "tall", "mechanical", "Sticks to the bed", "WARN",
               f"{tall[0].piece.label} is tall and narrow. Print it with a brim, or it can come loose.")


def _mm(s: Any) -> str:
    return " × ".join(f"{v:.0f}" if v >= 10 else f"{v:.3g}" for v in s) + " mm"


def _thin(k: Any, m: Made) -> str | None:
    """Where something disappears when a slice is shaved by half a wall and grown back. Level slices find thin walls, upright ones thin floors."""

    def shaved(solid: Any, z: float, share: float = 0.004) -> bool:
        s = k.slice(solid, z)
        a = _area(k.polys(s))
        left = _area(k.polys(k.grown(k.grown(s, -THIN / 2 + 0.02), THIN / 2 - 0.02)))
        return a - left > max(3.0, a * share)

    for i in range(12):
        z = m.size[2] * (i + 0.5) / 12
        if shaved(m.solid, z):
            return f" around {z:.0f} mm up"
    for turn in ((0, -90, 0), (90, 0, 0)):
        side = k.put(m.solid, turn, (0, 0, 0))
        b = k.bounds(side)
        if all(shaved(side, b[2] + (b[5] - b[2]) * f, 0.03) for f in (0.37, 0.61)):
            return " in a floor or a ledge"
    return None


def _over(k: Any, m: Made) -> float:
    """mm² that hang in the air. Every layer may reach out over the one below by its own height, and gaps up to BRIDGE print by themselves."""
    n = min(70, max(8, int(m.size[2] / 0.6)))
    dz, below, total = m.size[2] / n, None, 0.0
    for i in range(n):
        now = k.slice(m.solid, dz * (i + 0.5))
        if below is not None:
            free = k.grown(k.less(now, k.grown(below, dz * 1.15)), -BRIDGE / 2)
            total += _area(k.polys(free))
        below = now
    return total


def _boards(out: list[Check], made: list[Made]) -> None:
    cuts = [m for m in made if m.piece.make == "cut" and not plank(m.piece, m.size)]
    if big := [m for m in cuts if max(m.size[:2]) > SHEET[0] or min(m.size[:2]) > SHEET[1]]:
        _check(out, "sheet", "mechanical", "Fits a sheet", "FAIL",
               f"{big[0].piece.label} is {_mm(big[0].size)}. A usual sheet is {SHEET[0]:.0f} × {SHEET[1]:.0f} mm.")
    elif cuts:
        n = len(sheets([(m.piece.id, m.piece.material, m.size, len(m.placed)) for m in cuts]))
        kinds = {(m.piece.material, round(m.size[2], 1)) for m in cuts}
        _check(out, "sheet", "mechanical", "Fits a sheet", "PASS",
               f"All boards come out of {n} {'sheets' if n > 1 else 'sheet'} of {SHEET[0]:.0f} × {SHEET[1]:.0f} mm, with {KERF:.0f} mm for the saw"
               + (f". There are {len(kinds)} thicknesses." if len(kinds) > 1 else "."))


def _bars(out: list[Check], made: list[Made]) -> None:
    sawn = [m for m in made if m.piece.make == "saw" or plank(m.piece, m.size)]
    label = "Comes out of a bar" if any(m.piece.make == "saw" for m in sawn) else "Boards long enough"
    if not sawn:
        return
    if m := next((m for m in sawn if max(m.size) > whole(m.piece.material)), None):
        stuff, most = STUFF[m.piece.material].name, whole(m.piece.material) / 1000
        return _check(out, "bar", "mechanical", label, "FAIL",
                      f"{m.piece.label} is {max(m.size):.0f} mm long. {stuff} is sold in {most:.0f} m, so join it from two.")
    plan = bars([(m.piece.id, _bar(m), max(m.size), len(m.placed)) for m in sawn])
    each = {k: sum(k == q for q, _ in plan) for k, _ in plan}
    takes = [f"{n} × {whole(k) / 1000:.0f} m of {k}" for k, n in each.items()]
    _check(out, "bar", "mechanical", label, "PASS",
           f"It takes {', '.join(takes[:-1]) + ' and ' * (len(takes) > 1) + takes[-1]}, with {KERF:.0f} mm for every saw cut.")


def whole(kind: str) -> float:
    """How long a bar is in the shop."""
    return SHORT if kind.startswith("carbon") else PLANK if kind.startswith("pine") else BAR


def plank(p: Any, size: Sequence[float]) -> bool:
    """Whether a piece is sawn off a board of pine that is already as wide and as thick as it."""
    return p.make == "cut" and p.material.lower() == "pine" and sorted(size)[1] <= WIDE


def _bar(m: Made) -> str:
    """What to ask for in the shop. The weight of a meter tells how thick its wall is."""
    (a, b, long), stuff = sorted(m.size), STUFF[m.piece.material]
    if m.piece.material == "pine":
        return f"pine {_n(b)} × {_n(a)} mm"
    kg = kernel.volume(m.mesh)[0] / long * stuff.density
    return f"{stuff.name.lower()} {b:g} × {a:g} mm with {kg:.1f} kg per meter" + (f" ({m.piece.part})" if m.piece.part else "")


def bars(cuts: list[tuple[str, str, float, int]]) -> list[tuple[str, list[tuple[str, float]]]]:
    """Lengths (piece, kind of bar, mm, how many) laid out on whole bars, the longest first."""
    out: list[tuple[str, list[tuple[str, float]]]] = []
    every = [(kind, id, long) for id, kind, long, n in cuts for _ in range(n)]
    for kind, id, long in sorted(every, key=lambda c: (c[0], -c[2], c[1])):
        for q, on in out:
            if q == kind and sum(v + KERF for _, v in on) + long <= whole(kind):
                on.append((id, long))
                break
        else:
            out.append((kind, [(id, long)]))
    return out


Cut = tuple[str, float, float, float, float, bool]  # piece, x, y, wide, high on the sheet, and whether it lies turned


def sheets(cuts: list[tuple[str, str, tuple[float, float, float], int]]) -> list[tuple[str, float, list[Cut]]]:
    """Boards (piece, material, size, how many) laid out in rows, the widest first. Simple, so a person can follow it with a saw."""
    out = []
    kinds: dict[tuple[str, float], list[tuple[str, tuple[float, float, float]]]] = {}
    for id, stuff, size, n in cuts:
        kinds.setdefault((stuff, round(size[2], 1)), []).extend([(id, size)] * n)
    for (stuff, t), ms in kinds.items():
        ms = sorted(ms, key=lambda m: (-min(m[1][:2]), -max(m[1][:2])))
        pages: list[list] = []
        x = y = row = 0.0
        for id, size in ms:
            lay = size[1] > size[0]
            w, h = (size[1], size[0]) if lay else size[:2]
            if not pages or x + w > SHEET[0]:
                x, y, row = 0.0, y + row if pages else 0.0, 0.0
            if not pages or y + h > SHEET[1]:
                pages.append([])
                x = y = row = 0.0
            pages[-1].append((id, x, y, w, h, lay))
            x, row = x + w + KERF, max(row, h + KERF)
        out += [(stuff, t, p) for p in pages]
    return out


def _together(out: list[Check], k: Any, placed: list) -> list[Clash]:
    if len(placed) < 2:
        return []
    clash, box = [], [k.bounds(s) for _, _, s, _ in placed]
    near = {i: {i} for i in range(len(placed))}
    pairs = list(combinations(range(len(placed)), 2))
    if len(pairs) > 1500:
        _check(out, "clash", "mechanical", "Pieces fit together", "UNKNOWN", "It has too many pieces for us to compare all of them.")
        return []
    for i, j in pairs:
        a, b = box[i], box[j]
        if any(a[q] > b[q + 3] + 0.6 or b[q] > a[q + 3] + 0.6 for q in range(3)):
            continue
        both = k.both(placed[i][2], placed[j][2])
        v = 0.0 if k.empty(both) else kernel.volume(k.tris(both))[0]
        if v > 2:
            clash.append((v, placed[i][0].piece, placed[j][0].piece, k.bounds(both), i, j))
        if v > 0 or k.gap(placed[i][2], placed[j][2], 1.0) < 0.6:
            for x in near[i] | near[j]:
                near[x] = near[i] = near[i] | near[j]
    if clash:
        clash.sort(key=lambda c: -c[0])
        says = []
        for _, a, b, q, *_ in clash[:3]:
            wide = [q[r + 3] - q[r] for r in range(3)]
            r = min(range(3), key=lambda r: wide[r])  # the shortest way out
            says.append(f"{a.label} and {b.label.lower()} overlap by {max(0.01, wide[r]):.2g} mm in {'xyz'[r]}, around x {(q[0] + q[3]) / 2:.0f}, "
                        f"y {(q[1] + q[4]) / 2:.0f}, z {(q[2] + q[5]) / 2:.0f} of the finished thing.")  # fmt: skip
        _check(out, "clash", "mechanical", "Pieces fit together", "FAIL", " ".join(says), value=round(clash[0][0]), limit=0, unit="mm³")
    else:
        _check(out, "clash", "mechanical", "Pieces fit together", "PASS", "No two pieces are in the same place.")
    own = [i for i in range(len(placed)) if not placed[i][0].piece.apart]
    loose = [placed[i][0].piece.label for i in own if i not in near[own[0]] and placed[i][0] is not placed[own[0]][0]]
    if loose:
        _check(out, "loose", "mechanical", "Everything is held", "WARN",
               f"{' and '.join(dict.fromkeys(loose[:3]))} {'touch' if len(set(loose)) > 1 else 'touches'} nothing. Check what holds it.")
    by = {m.piece.id: s for m, _, s, _ in placed}
    for m, _, s, _ in placed:
        if (home := m.piece.inside) and home in by:
            a, b = k.bounds(s), k.bounds(by[home])
            far, side = max((v, s + "xyz"[q]) for q in range(3) for v, s in ((b[q] - a[q], "-"), (a[q + 3] - b[q + 3], "+")))
            if far > 0.05:
                _check(out, f"inside_{m.piece.id}", "mechanical", f"{m.piece.label} fits inside", "FAIL",
                       f"It sticks out by {far:.1f} mm towards {side}.", value=round(far, 1), limit=0, unit="mm")
    mid = [tuple((q[r] + q[r + 3]) / 2 for r in range(3)) for q in box]
    return [Clash(v, a.id, placed[i][1], b.id, placed[j][1], q, mid[i], mid[j]) for v, a, b, q, i, j in clash]


def _moves(out: list[Check], i: int, m: moves.Motion) -> None:
    unit = lambda v: f"{round(v) + 0}{m.unit}"  # noqa: E731
    whole = f"from {unit(m.span[0])} to {unit(m.span[1])}" + (f" with the {' and the '.join(x.lower() for x in m.without)} taken off" if m.without else "")
    if m.hit:
        far, a, b, deep, q = m.hit
        _check(out, f"move_{i}", "mechanical", f"Moves: {m.label}", "FAIL",
               f"It goes {whole}. At {unit(far)}, {a} and {b.lower()} are in the same place, about {deep:.1f} mm deep, around x {(q[0] + q[3]) / 2:.0f}, "
               f"y {(q[1] + q[4]) / 2:.0f}, z {(q[2] + q[5]) / 2:.0f}. That is so in {m.hits} of the {m.steps} places we looked at.",
               value=round(deep, 2), limit=0, unit="mm")  # fmt: skip
    elif m.skipped:
        _check(out, f"move_{i}", "mechanical", f"Moves: {m.label}", "UNKNOWN", "Too many pieces are near each other for us to follow all of the way.")
    else:
        _check(out, f"move_{i}", "mechanical", f"Moves: {m.label}", "PASS",
               f"It goes {whole} and nothing is in the way. We looked at {m.steps} places, up to {m.hop:.1f} mm apart.")
    for n, (j, need, has) in enumerate(m.needs):
        unit = "N" if j.how == "slide" else "N·m"
        what = f"{m.label}, joint {n + 1}" if len(m.needs) > 1 else m.label
        if has is None or need < 1e-4:
            continue
        ok = has >= need
        _check(out, f"push_{i}_{n}", "mechanical", f"Strong enough: {what}", "PASS" if has >= need * moves.SPARE else "WARN" if ok else "FAIL",
               f"It takes {_n(need)} {unit} to hold it at its worst place, and it has {_n(has)}."
               + ("" if has >= need * moves.SPARE else " Friction and getting it going come on top, so plan for half as much again." if ok else ""),
               value=round(has, 4), limit=round(need, 4), unit=unit)  # fmt: skip


# ------------------------------------------------------------------------------------------- strength


def _beam(d: Draw, q: Load, made: list[Made]) -> Beam | None:
    kg = value(q.kg, d.known)
    a, b = d.spot(q.held), d.spot(q.pulls)
    long = hypot(b[0] - a[0], b[1] - a[1])
    who = [m for m in made if q.piece in (None, m.piece.id)]
    if kg <= 0 or long < 1 or not who:
        return None
    k, yaw = d.k, degrees(atan2(b[1] - a[1], b[0] - a[0]))
    force, worst = kg * 9.81, None
    parts = []
    for m in who:
        for s, _ in m.placed[: 1 if q.piece else None]:  # one of them, when it is named
            # turned so that the way to the weight becomes z, and up becomes -x
            parts.append((m, k.put(k.put(s, (0, 0, 0), (-a[0], -a[1], 0)), (0, 0, -yaw), (0, 0, 0))))
    if q.aside:  # what pushes level is turned until it pushes down
        parts = [(m, k.put(s, (90, 0, 0), (0, 0, 0))) for m, s in parts]
    parts = [(m, k.put(s, (0, -90, 0), (0, 0, 0))) for m, s in parts]
    ways = {id(m): _layers(m, yaw) for m, _ in parts}
    n, bend = 24, 0.0
    for i in range(n):
        x = long * (i + 0.5) / n
        if q.how == "arm":
            moment, lever = force * (long - x), long - x
        else:
            moment = force * x * (long - x) / (2 * long) if q.spread else force * min(x, long - x) / 2
            lever = min(x, long - x) / 2
        cut = []
        for m, s in parts:
            polys = k.polys(k.slice(s, x))
            if polys:
                stuff = STUFF.get(m.piece.material, STUFF["pla"])
                cut.append((m, polys, stuff))
        if not cut:
            if q.how == "arm" and x > long * 0.9:
                continue
            return Beam(q, force, long, 99, 0, x, 0, "gap")
        _, _, inertia, half = _section([p for _, ps, _ in cut for p in ps])
        if inertia <= 0:
            continue
        if q.strip is not None:
            ys = [p[1] for _, ps, _ in cut for q_ in ps for p in q_]
            inertia *= min(1.0, max(1.0, value(q.strip, d.known)) / (max(ys) - min(ys)))
        ei = inertia * min(s.stiff for _, _, s in cut)
        mpa = moment * half / inertia
        limit = min(s.across if ways[id(m)] > 0.7 else s.along for m, _, s in cut)
        bend += moment * lever / ei * long / n
        if worst is None or mpa / limit > worst.stress:
            worst = Beam(q, force, long, mpa / limit, mpa, x, 0, "across the layers" if any(ways[id(m)] > 0.7 for m, _, _ in cut) else "",
                         any(m.piece.make == "print" for m, _, _ in cut),
                         all(m.piece.material in METAL and m.piece.make in ("cut", "saw") for m, _, _ in cut))  # fmt: skip
    if worst is None:
        return None
    worst.bend = bend
    if q.screws is not None and q.lever is not None:
        worst.pull = force * long / max(1.0, value(q.lever, d.known)) / max(1.0, value(q.screws, d.known))
    return worst


def _layers(m: Made, yaw: float) -> float:
    """1 when the printed layers are stacked along the way to the weight, 0 when they lie along it."""
    if m.piece.make != "print":
        return 0.0
    rx, ry, rz = (radians(v) for v in m.placed[0][1][3:])
    x = cos(rx) * sin(ry) * cos(rz) + sin(rx) * sin(rz)  # where the piece's own z points
    y = cos(rx) * sin(ry) * sin(rz) - sin(rx) * cos(rz)
    return abs(x * cos(radians(yaw)) + y * sin(radians(yaw)))


def _section(polys: list[Poly]) -> tuple[float, float, float, float]:
    """Area, middle, second moment about the level axis and the farthest fiber. Up is along x here."""
    area = first = second = 0.0
    xs = [p[0] for q in polys for p in q]
    for p in polys:
        for (x0, y0), (x1, y1) in zip(p, [*p[1:], p[0]], strict=True):
            c = x0 * y1 - x1 * y0
            area += c / 2
            first += (x0 + x1) * c / 6
            second += (x0 * x0 + x0 * x1 + x1 * x1) * c / 12
    if area <= 0:
        return 0, 0, 0, 0
    mid = first / area
    return area, mid, second - area * mid * mid, max(max(xs) - mid, mid - min(xs))


def _area(polys: list[Poly]) -> float:
    return sum((a[0] * b[1] - b[0] * a[1]) / 2 for p in polys for a, b in zip(p, [*p[1:], p[0]], strict=True))


def _holds(out: list[Check], i: int, b: Beam, q: Load, known: dict[str, float]) -> None:
    kg = value(q.kg, known)
    if b.where == "gap":
        return _check(out, f"hold_{i}", "physics", f"Holds {_n(kg)} kg", "FAIL",
                      f"Nothing connects the weight with what holds it, {b.at:.0f} mm along the way.", requirement=f"load:{i}", value=0, limit=kg)
    can = kg / b.stress if b.stress else 999
    ok = b.stress <= 1
    text = (f"{q.label} of {_n(kg)} kg pulls with {b.newton:.0f} N, {b.arm:.0f} mm from where it is held. " if q.how == "arm" else
            f"{q.label} of {_n(kg)} kg presses with {b.newton:.0f} N on {b.arm:.0f} mm between its supports. ")  # fmt: skip
    place, limit = f", {b.at:.0f} mm along," if q.how == "arm" else "", b.mpa / b.stress if b.stress else 0
    text += f"The weakest place{place} then carries {b.mpa:.1f} MPa of the {limit:.0f} MPa we allow"
    text += f" {b.where}. " if b.where else ". "
    text += (f"It would do about {_n(can)} kg." if can < 3 * kg else "That leaves room for more than three times as much.") if ok else (
        f"About {_n(can)} kg is the most. Make it thicker there, shorter, or wider.")
    easy = b.stress <= (CREEP if b.plastic else 0.9)
    if ok and not easy and b.plastic:
        text += " A weight that stays there for months slowly stretches printed plastic, and much faster above 40 °C, as in a car. For that, make it thicker."
    _check(out, f"hold_{i}", "physics", f"Holds {_n(kg)} kg", "PASS" if easy else "WARN" if ok else "FAIL", text,
           value=round(can, 2), limit=round(kg, 2), unit="kg", requirement=f"load:{i}")
    most = b.arm / (20 if q.how == "arm" else 200)
    if ok:
        _check(out, f"bend_{i}", "physics", "Bends", "PASS" if b.bend <= most else "WARN",
               f"About {b.bend:.1f} mm {'at its end' if q.how == 'arm' else 'in the middle'}. "
               + ("You won't see that." if b.bend <= most else "You will see that" + (". It springs back." if b.metal else ", and it grows over the years.")),
               value=round(b.bend, 2), limit=round(most, 2), unit="mm")
    if b.pull is not None:
        _check(out, f"wall_{i}", "physics", "Screws in the wall", "PASS" if b.pull < 200 else "WARN",
               f"The weight tries to tip it off the wall. That pulls each upper screw out with about {b.pull:.0f} N, the weight of {b.pull / 9.81:.0f} kg. "
               + ("A plug that suits your wall holds that." if b.pull < 200 else "Screw it into wood or solid masonry, not into plasterboard."))


# ------------------------------------------------------------------------------------------- standing


def _legs(out: list[Check], d: Draw, made: list[Made], g: float) -> None:
    """Whether thin legs fold under what they carry. An uneven floor puts all of it on two of them."""
    under = posts.posts(d.k, made)
    if not under or all(q.aside for q in d.thing.loads):
        return
    kg = g / 1000 + sum(value(q.kg, d.known) for q in d.thing.loads if not q.aside)
    each = kg / min(2, sum(p.n for p in under))
    can, p = min(((p.carries(s.along, s.stiff) / 9.81, p) for p in under if (s := STUFF.get(p.made.piece.material, STUFF["pla"]))), key=lambda c: c[0])
    on, most = "two of its legs, as on an uneven floor" if sum(p.n for p in under) > 1 else "its only leg", f"about {_n(can)} kg"
    text = f"With the weight and itself on {on}, each carries {_n(each)} kg. "
    text += (f"{p.made.piece.label} takes {'more than ten times that' if can > 10 * each else most} before it bends out to the side." if can >= each else
             f"{p.made.piece.label} bends out to the side at about {_n(can)} kg. Make it thicker or shorter, or brace it.")  # fmt: skip
    _check(out, "legs", "physics", "Legs stay straight", "PASS" if can >= each else "FAIL", text, value=round(can, 1), limit=round(each, 1), unit="kg")


def _joins(out: list[Check], d: Draw) -> None:
    """Whether bolts, screws, welds and glue carry what goes through them."""
    t = d.thing
    pieces = {p.id: p for p in t.pieces}
    for i, j in enumerate(t.joins):
        p, kg, pull, arm = pieces[j.piece], value(j.kg, d.known), value(j.out, d.known), value(j.arm, d.known)
        stuff = None if p.make in ("buy", "board") else p.material
        if kg <= 0 and pull <= 0:
            continue
        label, head = f"Holds together: {j.label}", f"{_n(kg)} kg" + (f", {_n(arm)} mm out," if arm else "") if kg > 0 else f"{_n(pull)} kg straight out"
        head += f" and {_n(pull)} kg straight out" if pull > 0 and kg > 0 else ""
        if j.how == "weld" and stuff not in joins.WELD:
            _check(out, f"join_{i}", "physics", label, "FAIL", f"{STUFF[stuff].name if stuff else p.label} can't be welded. Bolt or glue it.")
            continue
        known = {"screws": {*joins.WOOD, *joins.CUT}, "inserts": joins.MELTED, "glue": joins.GLUE}.get(j.how)
        if known is not None and stuff not in known:
            what = {"screws": "screws hold in wood and prints", "inserts": "inserts hold in PLA and PETG", "glue": "glue holds on wood, metal and prints"}
            _check(out, f"join_{i}", "physics", label, "UNKNOWN", f"We only know how {what[j.how]}, not in {p.label.lower()}.")
            continue
        sums = {"weld": _welded, "bolts": _bolted, "screws": _screwed if stuff in joins.WOOD else _held, "inserts": _held, "glue": _glued}[j.how]
        if not (said := sums(j, d.known, stuff or "", kg * joins.G, pull * joins.G, kg * joins.G * arm)):
            continue
        use, what, more, end = said
        ok, load = use.share <= 1, kg if kg > 0 else pull
        can = load / use.share
        room = "That leaves room for more than three times as much." if use.share < 1 / 3 else f"It would do about {_n(can)} kg."
        text = f"{room} {end}" if ok else f"About {_n(can)} kg is the most, then {use.what} takes more than we allow. {more}"
        slow = ok and use.share > CREEP and stuff in joins.CUT and j.how in ("screws", "inserts", "glue")
        text += " Plastic gives way slowly under a weight that never lets go, so leave more room." if slow else ""
        status = "WARN" if slow else "PASS" if ok else "FAIL"
        _check(out, f"join_{i}", "physics", label, status, f"{head} on {what}. {text}", value=round(can, 1), limit=round(load, 1), unit="kg")
    metal = any(p.make in ("cut", "saw") and p.material in METAL for p in t.pieces)
    if not t.joins and t.loads and metal and len(t.pieces) > 1:
        _check(out, "joins", "physics", "Holds together", "UNKNOWN",
               "This design doesn't say how its metal is joined where the weight goes through, so nothing has checked that.")  # fmt: skip


Said = tuple[joins.Use, str, str, str]


def _welded(j: Join, known: dict[str, float], stuff: str, aside: float, pull: float, tip: float) -> Said | None:
    high, wide, seam = value(j.high or 0, known), max(0.0, value(j.wide, known)), min(value(j.seam, known), value(j.wall, known))
    if min(high, seam) <= 0:
        return None
    what = f"a weld {_n(seam)} mm thick, {_n(high)} mm long on each side" + (f" and {_n(wide)} mm at the top and bottom" if wide else "")
    end = "That counts on a weld without holes or gaps." + (" The heat makes aluminium soft, and that is in the sum." if stuff == "aluminium" else "")
    return joins.weld(seam, wide, high, aside, pull, tip, stuff), what, "Make it thicker or longer, or bolt a plate over it.", end


def _bolted(j: Join, known: dict[str, float], stuff: str, aside: float, pull: float, tip: float) -> Said | None:
    n, size, top, lever = max(1.0, value(j.n, known)), value(j.d, known), max(1.0, value(j.top, known)), value(j.lever or 0, known)
    if size <= 0 or tip and lever <= 0:
        return None
    worst = pull / n + (tip / lever / top if tip else 0.0)
    use = joins.bolts(size, j.grade, n, aside, worst, stuff, value(j.wall, known))
    who = "The one that gets the most" if n > 1 else "It"
    what = f"{n:.0f} bolt{'s' if n > 1 else ''} M{size:g} of class {j.grade.upper()}"
    what += f". {who} is pulled with {_n(worst)} N and pushed aside with {_n(aside / n)} N"
    more = "Take a thicker wall or more bolts, or put a plate on it."
    if use.what == "the bolt":
        more = "Take thicker bolts, more of them, or put them further apart."
    return use, what, more, "Keep each hole at least two bolts away from the edge."


def _screwed(j: Join, known: dict[str, float], stuff: str, aside: float, pull: float, tip: float) -> Said | None:
    n, size, top, lever = max(1.0, value(j.n, known)), value(j.d, known), max(1.0, value(j.top, known)), value(j.lever or 0, known)
    through, deep = value(j.wall, known), value(j.deep or 0, known)
    if min(size, through) <= 0 or tip and lever <= 0:
        return None
    what = f"{n:.0f} wood screw{'s' if n > 1 else ''} of {_n(size)} mm that go{'' if n > 1 else 'es'} {_n(deep)} mm in"
    if deep < joins.GRIP * size - 0.5:
        return joins.Use(99.0, "a thread that short"), what, f"They have to go in {_n(joins.GRIP * size)} mm. Take longer ones.", ""
    use = joins.screws(size, n, through, deep, aside, pull / n + (tip / lever / top if tip else 0.0), stuff, j.end)
    more = "Take more or thicker ones, or let the weight rest on wood instead of on screws."
    if use.what == "the end of the board":
        more = "Screws don't hold a pull in the end of a board. Use a bracket or a bolt."
    return use, what + (", into the end of a board" if j.end else ""), more, "Glue makes it stronger, and that isn't counted."


def _held(j: Join, known: dict[str, float], stuff: str, aside: float, pull: float, tip: float) -> Said | None:
    n, size, top, lever = max(1.0, value(j.n, known)), value(j.d, known), max(1.0, value(j.top, known)), value(j.lever or 0, known)
    deep, wall, melted, many = value(j.deep or 0, known), value(j.wall, known), j.how == "inserts", "s" if value(j.n, known) > 1 else ""
    if min(size, deep) <= 0 or tip and lever <= 0:
        return None
    what = f"{n:.0f} insert{many} M{size:g}, {_n(deep)} mm long" if melted else f"{n:.0f} screw{many} of {_n(size)} mm, {_n(deep)} mm into the plastic"
    if melted and wall < joins.AROUND - 0.05:
        return joins.Use(99.0, "a wall that thin"), what, f"Leave {_n(joins.AROUND)} mm of plastic around each insert. Here it is {_n(wall)} mm.", ""
    use = joins.held(size, n, deep, aside, pull / n + (tip / lever / top if tip else 0.0), stuff, melted)
    more = "Take longer or thicker ones, or more of them, or a bolt with a nut that goes all the way through."
    end = "That is from tests of printed plastic, with two walls around the hole."
    return use, what, more, end


def _glued(j: Join, known: dict[str, float], stuff: str, aside: float, pull: float, tip: float) -> Said | None:
    high, wide = value(j.high or 0, known), value(j.wide, known)
    if min(high, wide) <= 0:
        return None
    what = f"glue on {_n(wide)} × {_n(high)} mm"
    if j.end and stuff in joins.WOOD:
        return joins.Use(99.0, "glue there"), what + ", at the end of a board", "The end of a board soaks it up. Add dowels, screws or a corner piece.", ""
    kind = "wood glue" if stuff in joins.WOOD else "epoxy on faces that were sanded and wiped clean"
    more = "Make the glued face larger, or add screws or bolts."
    return joins.glue(wide, high, aside, pull, tip, stuff), what, more, f"That counts on {kind}, on all of that face. It is easy to peel open from an edge."


def hull2(points: list[Line2]) -> list[Line2]:
    p = sorted(set(points))
    if len(p) < 3:
        return p

    def half(ps: list[Line2]) -> list[Line2]:
        out: list[Line2] = []
        for q in ps:
            while len(out) > 1 and (out[-1][0] - out[-2][0]) * (q[1] - out[-2][1]) - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0]) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]

    return half(p) + half(p[::-1])


def _inside(p: Line2, q: Line2, x: float, y: float) -> float:
    """How far a point lies on the left of the line from p to q."""
    return ((q[0] - p[0]) * (y - p[1]) - (q[1] - p[1]) * (x - p[0])) / (hypot(q[0] - p[0], q[1] - p[1]) or 1)


def _aside(k: Any, made: list[Made], low: list[float]) -> None:
    """What isn't in or on it is put in a row in front of it, so that it is in nobody's way."""
    x = low[0]
    for m in made:
        for i, (s, at) in enumerate(m.placed):
            b = k.bounds(s)
            by = (x - b[0], low[1] - 40 - b[4], low[2] - b[2])
            m.placed[i] = (k.put(s, (0, 0, 0), by), (*(a + c for a, c in zip(at[:3], by, strict=True)), *at[3:]))
            x += b[3] - b[0] + 20


def _middle(made: list[Made], known: dict[str, float], k: Any) -> tuple[float, float, float]:
    """Where its whole weight pulls."""
    mass, c = 0.0, [0.0, 0.0, 0.0]
    for m in made:
        for s, _ in m.placed:
            g, mid = grams(m, known), kernel.volume(k.tris(s))[1]
            mass += g
            c = [a + g * b for a, b in zip(c, mid, strict=True)]
    return tuple(x / (mass or 1) for x in c)  # type: ignore[return-value]


def _floats(out: list[Check], d: Draw, made: list[Made]) -> water.Float | None:
    w, known, k = d.thing.water, d.known, d.k
    if not w:
        return None
    if gone := set(w.hull) - {p.id for p in d.thing.pieces}:
        raise ValueError(f"`water` names no piece that exists: {', '.join(sorted(gone))}")
    hull = [s for m in made if m.piece.id in w.hull for s, _ in m.placed]
    total = sum(grams(m, known) * len(m.placed) for m in made)
    f = water.floats(k, k.join(hull), total, _middle(made, known, k), w.salt) if hull else None
    if not f:
        _check(out, "floats", "physics", "Floats", "FAIL",
               f"It sinks. All of its hull pushes away less water than the {total:.0f} g it weighs. Make the hull bigger or the rest lighter.")
        return None
    need = max(0.25 * (f.draft + f.deck), 0.03 * f.long)
    _check(out, "floats", "physics", "Floats", "PASS" if f.deck >= need else "WARN",
           f"It sits {f.draft:.0f} mm deep, and {f.deck:.0f} mm of the hull stay above the water."
           + ("" if f.deck >= need else " Small waves wash over that. Make the sides higher."), value=round(f.deck, 1), limit=round(need, 1), unit="mm")
    if f.gm <= 0:
        _check(out, "upright", "physics", "Stays upright", "FAIL",
               f"It turns over by itself: its weight is {-f.gm:.0f} mm too high. Put heavy things lower or make it wider.",
               value=round(f.gm, 1), limit=0, unit="mm")
    else:
        good = f.gm >= 0.06 * f.wide and f.back >= 60
        back = f"Tipped to about {f.back:.0f}°, it doesn't come back by itself." if f.back < 180 else "It comes back up from any angle, if no water gets in."
        _check(out, "upright", "physics", "Stays upright", "PASS" if good else "WARN",
               f"Its weight is {f.gm:.0f} mm below the point it swings around, with a waterline {f.wide:.0f} mm wide. {back}"
               + ("" if good else " Waves or a fast turn can be too much for it."), value=round(f.gm, 1), limit=round(0.06 * f.wide, 1), unit="mm")
    lean = max(f.trim, f.heel)
    far, side = max((abs(v), ("-" if v < 0 else "+") + "xy"[i]) for i, v in enumerate(f.off))
    _check(out, "level", "physics", "Floats level", "PASS" if lean < 1.5 else "WARN" if lean < 6 else "FAIL",
           f"It lies {f.trim:.1f}° down at one end and {f.heel:.1f}° to one side."
           + ("" if lean < 1.5 else f" Its weight sits {far:.0f} mm too far towards {side}, so move something heavy the other way: "
                                      f"{max(1, total / 4):.0f} g by {4 * far:.0f} mm, or twice that by half as much."),
           value=round(lean, 1), limit=1.5 if lean < 6 else 6, unit="°")
    if w.speed is not None and (v := value(w.speed, known)) > 0:
        fast, push, own = f.froude(v) > 0.42, f.drag(v), 0.4 * (9.81 * f.long / 1000) ** 0.5
        limit = (f"A hull this long runs easily up to {own:.1f} m/s. Beyond that it climbs its own bow wave and needs far more power." if fast
                 else f"A hull with a waterline of {f.long:.0f} mm runs easily up to {own:.1f} m/s.")  # fmt: skip
        _check(out, "speed", "physics", f"Goes {v:.2g} m/s", "WARN" if fast else "PASS",
               f"The water holds it back with about {_near(push)} N, so {_near(push * v)} W have to reach the water. {limit} "
               "On hulls that others measured, this sum was mostly within 25 %. A blunt one needs more.",
               value=round(v, 2), limit=round(own, 2), unit="m/s")
    return f


def _dives(out: list[Check], d: Draw, made: list[Made]) -> dict[str, float]:
    """All of it is under water. What keeps water out lifts, everything pulls, and the two decide whether it hovers and which way it hangs."""
    w, known, k = d.thing.water, d.known, d.k
    assert w and w.depth is not None
    if gone := set(w.hull) - {p.id for p in d.thing.pieces}:
        raise ValueError(f"`water` names no piece that exists: {', '.join(sorted(gone))}")
    rho, down = water.SALT if w.salt else water.FRESH, value(w.depth, known)
    total, low = sum(grams(m, known) * len(m.placed) for m in made), _middle(made, known, k)
    h = water.dive(k, k.join([s for m in made if m.piece.id in w.hull for s, _ in m.placed]))
    if not h:
        _check(out, "floats", "physics", "Hovers", "FAIL", "No room of its hull stays dry, so water fills it. Close it, with nothing open wider than 12 mm.")
        return {"gm": 0.0, "back": 0.0, "drag": 0.0, "lift": -total}
    up, at, guess = h.volume * rho, [h.volume * rho * v for v in h.at], []
    for m in made:
        for s, _ in m.placed if m.piece.id not in w.hull else []:
            size, mid = kernel.volume(k.tris(s))
            if h.has(mid):
                continue
            one = grams(m, known)
            if m.piece.wet_grams is not None:
                push = one - value(m.piece.wet_grams, known)
            elif m.piece.make in ("buy", "board") and one > 0.3e-3 * size:
                # Drawn as the room it takes, so its real volume is smaller. Anything lighter is foam, which fills its room.
                push = min(size * rho, one)
                guess.append(m.piece.label)
            else:
                push = size * rho
            up, at = up + push, [a + push * b for a, b in zip(at, mid, strict=True)]
    lift, high = up - total, [a / up for a in at]
    share = 100 * lift / total
    do = f" Add {(lift - 0.01 * total) * 1.1:.0f} g of lead, or make its rooms smaller."
    if lift < 0:
        do = f" Add {(0.01 * total - lift) * 1.25:.0f} ml of closed-cell foam, or take weight out."
    _check(out, "floats", "physics", "Hovers", "PASS" if 0 <= share <= 3 else "WARN" if -2 <= share <= 8 else "FAIL",
           f"Under water it {'rises' if lift >= 0 else 'sinks'} with {abs(lift):.0f} g, {abs(share):.1f} % of its weight. "
           "A little lift, up to 3 %, brings it back up when its power fails." + ("" if 0 <= share <= 3 else do),
           value=round(share, 1), limit=0 if share < 0 else 3, unit="%")  # fmt: skip
    if guess:
        _check(out, "wet", "physics", "Weight under water", "WARN",
               f"We don't know what the {' and the '.join(dict.fromkeys(guess[:4]))} {'weigh' if len(set(guess)) > 1 else 'weighs'} under water, and count "
               f"{'them' if len(set(guess)) > 1 else 'it'} as hovering at best. It is in the data sheet, or hang it from a scale in a bucket.")
    over = high[2] - low[2]
    roll = "It rolls easily." if over > 0 else "It turns over by itself."
    _check(out, "upright", "physics", "Stays upright", "PASS" if over >= 10 else "WARN" if over > 0 else "FAIL",
           f"What lifts it is {abs(over):.0f} mm {'above' if over >= 0 else 'below'} its weight."
           + ("" if over >= 10 else f" {roll} Put the battery lower or foam on top."),
           value=round(over, 1), limit=10 if over > 0 else 0, unit="mm")  # fmt: skip
    off = [low[i] - high[i] for i in (0, 1)]
    lean, i = max((degrees(atan2(abs(v), max(over, 0.1))), i) for i, v in enumerate(off))
    if over > 0:
        _check(out, "level", "physics", "Hangs level", "PASS" if lean < 5 else "WARN" if lean < 20 else "FAIL",
               f"It hangs {lean:.0f}° down on one side."
               + ("" if lean < 5 else f" Its weight sits {abs(off[i]):.0f} mm too far towards {'+' if off[i] > 0 else '-'}{'xy'[i]}, "
                                      "so move something heavy the other way: "
                                      f"{max(1, total / 4):.0f} g by {4 * abs(off[i]):.0f} mm."),
               value=round(lean, 1), limit=5 if lean < 20 else 20, unit="°")  # fmt: skip
    bar = rho * 1e6 * 9.81 * down / 1e5
    plastic = any(m.piece.id in w.hull and m.piece.make == "print" for m in made)
    _check(out, "pressure", "physics", f"Pressure at {_n(down)} m", "WARN",
           f"The water presses with {bar:.2g} bar more than the air inside, {bar * 1.02:.2g} kg on every cm². "
           "Nothing here checks whether its seals and its joints take that. "
           + ("Printed walls also let water through unless they are solid and coated. " if plastic else "")
           + "Lower it empty on a line, to one and a half times that depth, before anything electric goes in.", value=round(bar, 2), unit="bar")
    _walls(out, d, made, down, bar / 10)
    push = 0.0
    if w.speed is not None and (v := value(w.speed, known)) > 0:
        front = _area(k.shadow(k.put(k.join([s for m in made for s, _ in m.placed]), (0, -90, 0), (0, 0, 0))))
        push = 0.5 * rho * 1e6 * v * v * front * 1e-6
        _check(out, "speed", "physics", f"Goes {v:.2g} m/s", "PASS",
               f"Along x the water holds it back with about {_near(push)} N, so {_near(push * v)} W have to reach the water. "
               "We count it as a blunt block, and a cable isn't in it.",
               value=round(v, 2), unit="m/s")  # fmt: skip
    return {"gm": over, "back": 180.0 if over > 0 else 0.0, "drag": push, "lift": lift}


def _walls(out: list[Check], d: Draw, made: list[Made], down: float, mpa: float) -> None:
    """Whether the walls take the pressure: worked out for what is made here, and what its maker says for what is bought."""
    w, known, k = d.thing.water, d.known, d.k
    assert w
    hull = [m for m in made if m.piece.id in w.hull]
    if bought := [m for m in hull if m.piece.make in ("buy", "board")]:
        said = {m.piece.label: value(m.piece.rated, known) for m in bought if m.piece.rated is not None}
        no = list(dict.fromkeys(m.piece.label for m in bought if m.piece.label not in said))
        low = min(said, key=lambda x: said[x], default="")
        text = f"The {low} is made for {_n(said[low])} m" + (", and the others you buy for at least as much." if len(said) > 1 else ".") if low else ""
        if low and said[low] < down:
            text += " That is less than it dives. Take a stronger one."
        elif low and said[low] < 1.25 * down:
            text += " That leaves almost nothing over. Take a stronger one, or stay higher."
        if no:
            text += f" Nothing says how deep the {' and the '.join(no[:4])} may go. Look for a depth rating before you buy {'them' if len(no) > 1 else 'it'}."
        _check(out, "rated", "physics", "Bought parts of its hull", "FAIL" if low and said[low] < down else "WARN" if no or said[low] < 1.25 * down else "PASS",
               text.strip(), value=round(said[low], 1) if low else None, limit=round(1.25 * down, 1), unit="m")  # fmt: skip
    solids = [(m, s) for m in hull for s, _ in m.placed]
    worst = None
    for one in deep.walls(k, [s for _, s in solids]):
        ours = [solids[i][0] for i in one.pieces if solids[i][0].piece.make not in ("buy", "board")]
        if not ours or len(ours) < len(one.pieces) or one.thick <= 0:
            continue
        for m in ours:
            stuff = STUFF[m.piece.material]
            breaks = stuff.along * (2.0 if m.piece.material in METAL else 2.5)  # what we allow is far below where it gives way
            if worst is None or one.holds(stuff.stiff, breaks) < worst[0]:
                worst = one.holds(stuff.stiff, breaks), one, m, stuff, breaks
    if worst is None:
        return
    holds, one, m, stuff, breaks = worst
    far, name = down * holds / mpa, m.piece.label
    how = {
        "tube": f"The {name} caves in at about {_n(round(far))} m: {_n(one.wide)} mm wide, {one.thick:.1f} mm thick and {_n(one.long)} mm from end to end.",
        "dome": f"The {name} caves in at about {_n(round(far))} m: a dome {one.thick:.1f} mm thick, curved like a ball of {_n(2 * one.wide)} mm.",
        "lid": f"The {name} breaks at about {_n(round(far))} m: a flat lid {one.thick:.1f} mm thick over {_n(one.wide)} mm.",
        "side": f"The {name} breaks at about {_n(round(far))} m: a flat side of {_n(one.wide)} × {_n(one.long)} mm, {one.thick:.1f} mm thick.",
    }[one.what]
    if far < deep.SPARE * down:
        thick = one.thick
        while thick < one.wide / 3 and replace(one, thick=thick).holds(stuff.stiff, breaks) < deep.SPARE * mpa:
            thick *= 1.02
        how += f" We want {deep.SPARE:g} times as deep as it goes. {thick:.1f} mm would do"
        how += ", and a round tube takes far more than a box." if one.what == "side" else "."
    if m.piece.make == "print":
        how += " That is for solid plastic, so print it with 100 % infill."
    _check(out, "walls", "physics", f"Walls at {_n(down)} m", "PASS" if far >= deep.SPARE * down else "WARN" if far >= 1.5 * down else "FAIL", how,
           value=round(far, 1), limit=round(deep.SPARE * down, 1), unit="m")


def _flies(out: list[Check], d: Draw, made: list[Made]) -> dict[str, float]:
    """Propellers against its weight, and wings against its speed."""
    a, known, k = d.thing.air, d.known, d.k
    assert a
    if gone := ({r.piece for r in a.rotors} | {r.motor for r in a.rotors if r.motor} | set(a.wings)) - {p.id for p in d.thing.pieces}:
        raise ValueError(f"`air` names no piece that exists: {', '.join(sorted(gone))}")
    total, low = sum(grams(m, known) * len(m.placed) for m in made), _middle(made, known, k)
    newton, up, ahead = total / 1000 * air.G, [], []
    for r in a.rotors:
        size, volts, kv = value(r.d, known), value(r.volts, known), value(r.kv, known)
        if min(size, volts, kv, value(r.pitch, known)) <= 0:
            raise ValueError("a rotor needs d, pitch, volts and kv above 0")
        motor = next((m for m in made if m.piece.id == r.motor), None)
        ohm, idle = air.guess(kv, max(3.0, grams(motor, known) if motor else 0.04 * size**1.4))
        if r.ohm is not None and ohm / 8 < (said := value(r.ohm, known)) < ohm * 8:  # some data sheets write Ω and mean mΩ
            ohm = said
        idle = idle if r.idle is None else value(r.idle, known)
        drive = air.Drive(air.Prop(size / 1000, value(r.pitch, known) / 1000, value(r.blades, known)), air.Motor(kv, ohm, idle), volts)
        for m in made:
            for s, _ in m.placed if m.piece.id == r.piece else []:
                b = k.bounds(s)
                long, at = [b[i + 3] - b[i] for i in range(3)], [(b[i + 3] + b[i]) / 2 for i in range(3)]
                if max(long) < 0.9 * size:
                    raise ValueError(f"{m.piece.label}: draw the whole disc it sweeps, {size:.0f} mm across")
                (up if long[2] == min(long) else ahead).append((r, drive, at, size))
    got = {"hover": 0.0, "cruise": 0.0, "stall": 0.0, "spare": 0.0}
    if up:
        got |= _hovers(out, d, up, newton, low)
    if a.wings:
        wings = air.wings(k, [s for m in made if m.piece.id in a.wings for s, _ in m.placed])
        if not wings:
            raise ValueError("`air` has wings, but nothing of them is left when code cuts through them along x")
        discs = {r.piece for r in a.rotors}
        rest = [s for m in made if m.piece.id not in discs | set(a.wings) for s, _ in m.placed]
        ways = ((0, 0, 0), (90, 0, 0), (0, -90, 0)) if rest else ()
        body = sum(_area(k.shadow(k.put(k.join(rest), way, (0, 0, 0)))) for way in ways)  # seen from three sides
        plane = air.Plane(wings, 2.05 * sum(w.area for w in wings) + 1.7 * body / 1e6, newton)
        got |= _soars(out, d, plane, ahead, low)
    elif not up:
        raise ValueError("nothing in `air` lifts it: its propellers face forward and there are no wings")
    if ahead and not up:
        got["spare"] = sum(q[1].full()[0] for q in ahead) / newton
    for r, drive, _, size in {q[0].piece: q for q in up + ahead}.values():
        most, amps = value(r.amps, known) if r.amps is not None else None, drive.full()[1]
        if most is not None:
            _check(out, f"amps_{r.piece}", "electrical", "Motor at full power", "PASS" if amps <= most else "WARN" if amps <= 1.3 * most else "FAIL",
                   f"Turning a propeller of {size:.0f} mm, it takes about {amps:.0f} A at full power, and it is made for {most:.0f} A."
                   + ("" if amps <= most else " Take a smaller propeller, less pitch, or a motor that turns more slowly."),
                   value=round(amps, 1), limit=round(most, 1), unit="A")  # fmt: skip
    return got


def _hovers(out: list[Check], d: Draw, up: list, newton: float, low: tuple[float, float, float]) -> dict[str, float]:
    parts = air.shares([(at[0], at[1]) for _, _, at, _ in up], low[0], low[1])
    x, y = (sum(p * q[2][i] for p, q in zip(parts, up, strict=True)) - low[i] for i in (0, 1))
    size, off, even = up[0][3], hypot(x, y), 1 / len(up)
    ok = min(parts) > 0
    watts = sum(q[1].needs(newton * (p if ok else even))[0] for p, q in zip(parts, up, strict=True))  # sums need it even when it can't hover
    spare = min(q[1].full()[0] / (newton * p) for p, q in zip(parts, up, strict=True)) if ok else 0.0
    if off > 0.02 * size or not ok or abs(sum(parts) - 1) > 0.02:
        middle = [sum(q[2][i] for q in up) / len(up) - low[i] for i in (0, 1)]
        i = max((0, 1), key=lambda j: abs(middle[j]))
        _check(out, "level", "physics", "Hangs level in the air", "FAIL",
               f"Its propellers can't hold it level: its weight sits {abs(middle[i]):.0f} mm too far towards {'-' if middle[i] > 0 else '+'}{'xy'[i]}. "
               "Move the battery the other way.", value=round(abs(middle[i]), 1), limit=round(0.02 * size, 1), unit="mm")  # fmt: skip
    else:
        worst = max(parts) / even
        _check(out, "level", "physics", "Hangs level in the air", "PASS" if worst < 1.1 else "WARN",
               f"The hardest working propeller lifts {100 * (worst - 1):.0f} % more than an even share."
               + ("" if worst < 1.1 else " Move the battery so that the weight sits in the middle of them."), value=round(worst, 2), limit=1.1)
    _check(out, "lifts", "physics", "Takes off", "PASS" if spare >= 1.8 else "WARN" if spare >= 1.3 else "FAIL",
           f"At full power its propellers lift {spare:.1f} times its weight of {newton / air.G * 1000:.0f} g. It takes 1.8 to climb and to stay calm in wind. "
           "In 416 bench tests by a maker of motors, this sum was mostly between 10 % too low and 30 % too high.",
           value=round(spare, 2), limit=1.8, unit="times")
    if spare > 1:
        _check(out, "hover", "physics", "Power to hover", "PASS",
               f"About {watts:.0f} W from the battery, {newton / air.G * 1000 / watts:.1f} g for each watt. Arms and a body under the propellers cost more.",
               value=round(watts, 1), unit="W")  # fmt: skip
    near = min((hypot(p[2][0] - q[2][0], p[2][1] - q[2][1]) - (p[3] + q[3]) / 2 for i, p in enumerate(up) for q in up[:i]), default=1.0)
    if near < 0:
        _check(out, "overlap", "physics", "Room between the propellers", "WARN",
               f"Two of them overlap by {-near:.0f} mm, seen from above. The lower one works in the wind of the other, so it needs more power than our sum.")
    return {"hover": watts, "spare": spare}


def _soars(out: list[Check], d: Draw, p: air.Plane, ahead: list, low: tuple[float, float, float]) -> dict[str, float]:
    main, slow = p.wings[0], p.stall
    front = 100 * (low[0] / 1000 - p.neutral) / main.chord
    _check(out, "balance", "physics", "Balance", "PASS" if 5 <= front <= 25 else "WARN" if 0 < front <= 40 else "FAIL",
           f"Its weight sits {abs(front) / 100 * main.chord * 1000:.0f} mm {'in front of' if front >= 0 else 'behind'} the point where its wings balance, "
           f"{abs(front):.0f} % of the wing's depth. "
           + ("Between 5 and 25 % it flies calmly." if 5 <= front <= 25 else "It tips over in the air. Move heavy things forward, or make the tail larger."
              if front <= 0 else "Bring it to 5 to 25 %: " + ("move heavy things forward." if front < 5 else "move heavy things back, or the wing forward."))
           + " A thick body in front of the wing takes a few percent away.", value=round(front, 1), limit=5 if front < 5 else 25, unit="%")  # fmt: skip
    side = abs(low[1] / 1000) / main.span
    if side > 0.005:
        _check(out, "roll", "physics", "Left and right", "WARN" if side < 0.02 else "FAIL",
               f"Its weight sits {abs(low[1]):.0f} mm to one side, so it rolls. Move something across.", value=round(abs(low[1]), 1), limit=0, unit="mm")
    v = value(d.thing.air.speed, d.known) if d.thing.air and d.thing.air.speed is not None else 0.0
    best, far = p.best
    text = f"Its wing of {main.area * 100:.0f} dm² carries it from about {slow:.1f} m/s on. "
    if v <= 0:
        _check(out, "speed", "physics", "Flying speed", "PASS",
               text + f"It glides furthest at {best:.1f} m/s, about {far:.0f} m for each meter of height.", value=round(best, 1), unit="m/s")
        return {"stall": slow}
    _check(out, "speed", "physics", f"Flies {v:.3g} m/s", "PASS" if v >= air.EASY * slow else "WARN" if v >= 1.15 * slow else "FAIL",
           text + (f"At {v:.3g} m/s a gust doesn't stall it." if v >= air.EASY * slow else
                   f"Fly {air.EASY * slow:.1f} m/s or faster, or give it a larger wing. Close to its slowest speed a gust stalls it, "
                   "and small planes that others measured needed up to three times the power we work out."),
           value=round(v, 2), limit=round(air.EASY * slow, 2), unit="m/s")  # fmt: skip
    if not ahead:
        return {"stall": slow}
    push = p.drag(v)
    each = push / len(ahead)
    watts, most = sum(q[1].needs(each, v)[0] for q in ahead), sum(q[1].full(v)[0] for q in ahead)
    climb = 100 * (most - push) / p.newton
    _check(out, "climbs", "physics", "Climbs", "PASS" if climb >= 15 else "WARN" if climb > 3 else "FAIL",
           f"The air holds it back with about {_near(push)} N, and at full power its propellers push with {_near(most)} N at that speed. "
           + (f"What is left makes it climb {climb:.0f} m on 100 m." if climb > 0 else "It can't keep that speed.")
           + ("" if climb >= 15 else " Give it a stronger motor, a propeller with more pitch, or less weight."),
           value=round(climb), limit=15, unit="m")  # fmt: skip
    if most >= push:
        _check(out, "cruise", "physics", "Power to fly level", "PASS",
               f"About {watts:.0f} W from the battery at {v:.3g} m/s. A small plane that others measured "
               "needed 0.8 to 1.4 times this sum. Wheels and struts cost more.", value=round(watts, 1), unit="W")  # fmt: skip
    return {"stall": slow, "cruise": watts}


def _drives(out: list[Check], d: Draw, made: list[Made]) -> dict[str, float]:
    """Its wheels on the ground, against its weight and what their motors give."""
    a, known, k = d.thing.ground, d.known, d.k
    assert a
    if gone := ({w.piece for w in a.wheels} | {w.motor for w in a.wheels if w.motor}) - {p.id for p in d.thing.pieces}:
        raise ValueError(f"`ground` names no piece that exists: {', '.join(sorted(gone))}")
    get = lambda v: None if v is None else value(v, known)  # noqa: E731
    all_low = min(k.bounds(s)[2] for m in made for s, _ in m.placed)
    wheels, high = [], []
    for w in a.wheels:
        rpm, nm, volts, ratio = get(w.rpm), get(w.nm), get(w.volts), value(w.ratio, known)
        motor = None
        if w.motor or rpm is not None or nm is not None:
            if not (rpm and nm and volts) or min(rpm, nm, volts, ratio) <= 0:
                raise ValueError(f"the wheel `{w.piece}` has a motor, so it needs volts, rpm and nm above 0")
            amps = get(w.amps) or rpm / 60 * 6.283 * nm / volts / 0.5  # half of it gets lost, a little more than in most gearmotors of Pololu
            motor = ground.Motor(rpm / ratio, nm * ratio * (0.9 if ratio != 1 else 1), amps, get(w.idle) or 0.06 * amps, volts)
        for m in made:
            for s, _ in m.placed if m.piece.id == w.piece else []:
                b = k.bounds(s)
                wheels.append(ground.Wheel(((b[0] + b[3]) / 2, (b[1] + b[4]) / 2), b[5] - b[2], motor))
                high.append((b[2] - all_low, m.piece.label))
    if not any(w.motor for w in wheels):
        raise ValueError("nothing in `ground` drives it: at least one of its wheels needs a motor")
    total, mid = sum(grams(m, known) * len(m.placed) for m in made), _middle(made, known, k)
    load = max(0.0, (get(a.load) or 0.0) * 1000)
    if load:
        b = [k.bounds(s) for m in made if m.piece.id == a.on for s, _ in m.placed]
        if not b:
            raise ValueError("`ground.on` has to name the piece that the load lies on")
        at = ((min(q[0] for q in b) + max(q[3] for q in b)) / 2, (min(q[1] for q in b) + max(q[4] for q in b)) / 2, max(q[5] for q in b) + (get(a.high) or 0.0))
        mid = tuple((m * total + p * load) / (total + load) for m, p in zip(mid, at, strict=True))
        total += load
    grip, roll = get(a.grip), get(a.roll)
    if grip is not None and not 0.05 <= grip <= 1.2 or roll is not None and not 0.002 <= roll <= 0.6:
        raise ValueError("`grip` and `roll` in `ground` are shares, such as 0.4 and 0.1")
    cart = ground.Cart(wheels, total / 1000 * ground.G, (mid[0], mid[1], mid[2] - all_low), a.floor, get(a.pull) or 0.0, roll, grip)
    floor = {"hard": "a hard floor", "carpet": "carpet", "packed": "firm earth"}.get(a.floor, a.floor)

    up, what = max(high)
    if up > 2:
        _check(out, "grounded", "physics", "All wheels touch the ground", "FAIL",
               f"{what} hangs {up:.0f} mm above the ground. Whatever touches it first drags, so put all wheels at the same height.",
               value=round(up, 1), limit=2, unit="mm")
    own = {w.piece for w in a.wheels}
    under = min(((k.bounds(s)[2] - all_low, m.piece.label) for m in made if m.piece.id not in own for s, _ in m.placed), default=(999.0, ""))
    need = ground.FLOORS[a.floor][2]
    if under[0] < need:
        _check(out, "clearance", "physics", "Room under it", "WARN",
               f"{under[1]} hangs {under[0]:.0f} mm above the ground. On {floor} it should have {need:.0f} mm, or it gets stuck.",
               value=round(under[0], 1), limit=need, unit="mm")
    if len({(round(w.at[0]), round(w.at[1])) for w in wheels}) < 3:
        _check(out, "balances", "physics", "Keeps its balance", "WARN",
               "On two wheels it falls over unless its program balances it all the time. That needs a motion sensor and fast motors. Nothing here checks it.")

    fast, flat = cart.fastest, cart.share()
    v = get(a.speed)
    if v:
        _check(out, "drives", "physics", f"Drives {v:.2g} m/s", "PASS" if fast >= 1.1 * v else "WARN" if fast >= v else "FAIL",
               f"At full power it reaches about {fast:.2g} m/s on {floor}."
               + ("" if fast >= 1.1 * v else " Take a motor that turns faster, larger wheels, or less weight."),
               value=round(fast, 2), limit=round(v, 2), unit="m/s")  # fmt: skip
    ok = flat <= ground.STEADY
    _check(out, "pulls", "physics", "Motors on the flat", "PASS" if ok else "WARN" if flat <= 0.4 else "FAIL",
           f"Rolling {'it and its load, together' if load else 'its'} {_kg(total)} over {floor} takes about {_near(cart.drag())} N. "
           f"That is {100 * flat:.0f} % of what stops its motors. "
           + ("Up to 25 % they can do for hours." if ok else "Above 25 % they get hot. Take stronger ones, more gears or smaller wheels."),
           value=round(100 * flat), limit=25, unit="%")  # fmt: skip
    steep, why = cart.steepest
    if (slope := get(a.slope)) is not None and slope > 0:
        stop = {"motors": "Then its motors need more than half of what stops them.", "grip": "Then its driven wheels slip.",
                "tips": "Then it tips over backwards."}.get(why, "")  # fmt: skip
        more = {"motors": " Take stronger motors, more gears or smaller wheels.", "grip": " Drive more of its wheels, or put more weight on the driven ones.",
                "tips": " Put its weight lower or further forward."}.get(why, "")  # fmt: skip
        _check(out, "slope", "physics", f"Climbs {slope:.3g}°", "PASS" if steep >= 1.15 * slope else "WARN" if steep >= slope else "FAIL",
               f"{'With its load it' if load else 'It'} gets up {steep:.0f}°, {100 * tan(radians(steep)):.0f} m on 100 m. {stop}"
               + (f" Its wheels are counted with a grip of {cart.rubber:g}." if why == "grip" else "") + ("" if steep >= 1.15 * slope else more),
               value=round(steep, 1), limit=round(slope, 1), unit="°")  # fmt: skip
    drives = [w for w in wheels if w.motor]
    if not a.steers and len(wheels) > 2:
        turn = cart.turning()
        if turn > ground.SHORT:
            _check(out, "turns", "physics", "Turns on the spot", "WARN" if turn < 0.9 else "FAIL",
                   f"Its wheels have to slide sideways to turn it, and that takes {100 * turn:.0f} % of what stops its motors. "
                   "Move the driven wheels closer together along x, make it wider, or use casters or wheels with rollers.",
                   value=round(100 * turn), limit=50, unit="%")  # fmt: skip
        if len({w.at[1] > mid[1] for w in drives}) < 2:
            _check(out, "steers", "physics", "Turns", "WARN", "Only one side of it is driven and nothing steers it, so it drives in circles.")
    pace = min(v, fast) if v else 0.7 * fast
    watts = cart.watts(pace)
    _check(out, "driving", "physics", "Power to drive", "PASS",
           f"About {_near(watts)} W from the battery at {pace:.2g} m/s on {floor}, without the electronics. Turns, bumps and starts cost more.",
           value=round(watts, 2), unit="W")  # fmt: skip
    return {"drive": watts, "fast": fast, "climb": steep}


def _warms(out: list[Check], d: Draw, made: list[Made]) -> dict[str, float]:
    """How warm it gets in its housing, and whether that softens the walls."""
    h, known, k = d.thing.heat, d.known, d.k
    assert h
    if gone := set(h.housing) - {p.id for p in d.thing.pieces}:
        raise ValueError(f"`heat` names no piece that exists: {', '.join(sorted(gone))}")
    parts = [(m, s) for m in made if m.piece.id in h.housing for s, _ in m.placed]
    if not parts:
        raise ValueError("nothing is left of the housing that `heat` names")
    watts, around, most = value(h.watts, known), value(h.air, known), value(h.most, known)
    if watts < 0:
        raise ValueError("`heat` needs `watts` of 0 or more")
    whole = k.join([s for _, s in parts])
    b = k.bounds(whole)
    size = [b[i + 3] - b[i] for i in range(3)]
    top, *sides = (_area(k.shadow(k.put(whole, way, (0, 0, 0)))) / 1e6 for way in ((0, 0, 0), (90, 0, 0), (0, -90, 0)))
    area = top * (1 if d.thing.stands else 2) + 2 * sum(sides)
    printed = [m.piece for m, _ in parts if m.piece.make in ("print", "cut", "saw")]
    stuff = min((p.material for p in printed), key=lambda s: heat.SOFT[s], default=None)
    solid = sum(kernel.volume(k.tris(s))[0] for m, s in parts if m.piece in printed) / 1e9
    look = next((p.look for p in printed if p.look), None)
    box = heat.Box(area, (min(size[0], size[1]) + size[2]) / 1000, min(0.02, solid / (2 * top + 2 * sum(sides))), heat.LEADS[stuff] if stuff else None,
                   top * heat.TAKES.get(look or "", 0.7))  # fmt: skip
    warm, wall = box.inside(watts, around, h.sun)
    where = f"With {_near(watts)} W in it, on a day of {around:.0f} °C{' in the sun' if h.sun else ''}"
    vents = "" if h.sealed else " Its openings make it cooler than that, and how much isn't worked out."
    more = " Make it larger, use less power, open it below and above, or lead the heat out through metal."
    _check(out, "warm", "physics", "Warmth inside", "PASS" if warm <= most - 5 else "WARN" if warm <= most or not h.sealed else "FAIL",
           f"{where}, the air inside gets about {warm:.0f} °C, and {most:.0f} °C is the limit.{vents}" + ("" if warm <= most - 5 else more)
           + " Chips are warmer than the air around them.", value=round(warm, 1), limit=round(most, 1), unit="°C")  # fmt: skip
    if stuff and wall > heat.SOFT[stuff] - 5:
        soft = heat.SOFT[stuff]
        _check(out, "soft", "physics", "Walls stay hard", "WARN" if wall <= soft or not h.sealed else "FAIL",
               f"{where}, its walls get about {wall:.0f} °C.{vents} {STUFF[stuff].name} shouldn't get above {soft:.0f} °C."
               + (" Print it in PETG, or in white." if stuff == "pla" else " Give it a lighter color or shade."),
               value=round(wall, 1), limit=soft, unit="°C")  # fmt: skip
    return {"warm": warm}


def _stands(out: list[Check], placed: list, thing: Thing, d: Draw, known: dict[str, float]) -> None:
    low = min(v[2] for *_, t in placed for v in t[0])
    foot = hull2([(round(v[0], 2), round(v[1], 2)) for *_, t in placed for v in t[0] if v[2] < low + 0.2])
    mass, c = 0.0, [0.0, 0.0, 0.0]
    for m, _, _, t in placed:
        g, mid = grams(m, known), kernel.volume(t)[1]
        mass += g
        c = [a + g * b for a, b in zip(c, mid, strict=True)]
    middle = tuple((max(p[i] for p in foot) + min(p[i] for p in foot)) / 2 for i in (0, 1))
    loads = [(value(q.kg, known) * 1000, d.spot(q.pulls) if q.how == "arm" else (*middle, d.spot(q.held)[2])) for q in thing.loads if not q.aside]
    worst = None
    for extra in [None, *loads]:
        g, at = extra or (0.0, (0.0, 0.0, 0.0))
        total = mass + g or 1.0
        x, y, z = ((a + g * b) / total for a, b in zip(c, at, strict=True))
        edge = min(_inside(p, q, x, y) for p, q in zip(foot, [*foot[1:], foot[0]], strict=True)) if len(foot) > 2 else -1.0
        tilt = degrees(atan2(edge, max(z - low, 1)))
        if worst is None or tilt < worst[0]:
            worst = (tilt, edge, extra is not None)
    assert worst
    tilt, edge, loaded = worst
    who = "with its weight on it" if loaded else "empty"
    if edge <= 0:
        _check(out, "stands", "physics", "Stands", "FAIL",
               f"It tips over, {who}: the middle of the weight is {-edge:.0f} mm outside its foot.", value=round(edge, 1), limit=0, unit="mm")
    else:
        _check(out, "stands", "physics", "Stands", "PASS" if tilt >= 8 else "WARN",
               f"You can tilt it {tilt:.0f}° before it falls, {who}."
               + ("" if tilt >= 8 else " A bump is enough, so fix it to something or make its foot wider."), value=round(tilt, 1), limit=8, unit="°")
    if edge <= 0 or len(foot) < 3:
        return
    sides = list(zip(foot, [*foot[1:], foot[0]], strict=True))
    for q in thing.loads:
        if q.edge is not None:
            _sits(out, q, placed, sides, mass / 1000, [v / (mass or 1) for v in c], low, known)
    high = max(v[2] for *_, t in placed for v in t[0]) - low
    if high >= TALL and mass >= HEAVY * 1000:
        at = min(high, REACH)
        push = min(_inside(p, q, c[0] / mass, c[1] / mass) for p, q in sides) * mass / 1000 * air.G / at
        _check(out, "pushed", "physics", "Pushed at the top", "PASS" if push >= PUSH else "WARN",
               f"A push at {at:.0f} mm tips it over when it is as strong as lifting {push / air.G:.1f} kg."
               + ("" if push >= PUSH else " A child that climbs it does that. Fix it to the wall at the top."), value=round(push, 1), limit=PUSH, unit="N")


def _sits(out: list[Check], q: Any, placed: list, sides: list, kg: float, c: list[float], low: float, known: dict[str, float]) -> None:
    """Someone at its edge, as chairs are tested: 60 mm in from the edge, with a small push outward."""
    who = value(q.edge, known)
    top = [v for m, _, _, t in placed for v in t[0] if q.piece in (None, m.piece.id)]
    if not top or who <= 0:
        return
    high = max(v[2] for v in top)
    rim = [v for v in top if v[2] > high - 1]
    least, over = inf, 0.0
    for a, b in sides:
        far = [_inside(a, b, v[0], v[1]) for v in rim]
        x = min(min(far) + SITS, (min(far) + max(far)) / 2)  # how far inside this edge of the foot they are. Below 0 they are outside it
        rest = kg * _inside(a, b, c[0], c[1]) - NUDGE / air.G * (high - low)
        most = inf if x >= 0 and rest + who * x >= 0 else max(0.0, rest / -x) if x < 0 else 0.0
        if most < least:
            least, over = most, -x
    ok = least >= who
    _check(out, "edge", "physics", "Someone at its edge", "PASS" if ok else "FAIL",
           (f"With {who:.0f} kg near any edge it stays up." if ok else
            f"With {who:.0f} kg near its edge it tips over. That spot is {over:.0f} mm outside its feet, and {least:.0f} kg is the most there. "
            "Set its feet further out." if over > 0 else f"With {who:.0f} kg near its edge a small push tips it over. Set its feet further out."),
           value=None if least == inf else round(least, 1), limit=round(who, 1), unit="kg")
