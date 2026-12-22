"""What flies: motors, propellers, frames, packs and whole drones. Heights start at the motor's mounting face unless a function says otherwise."""

from __future__ import annotations

from math import atan2, cos, degrees, hypot, pi, radians, sin, sqrt

from .. import frame as fr
from ..schemas import Part
from . import elec as e
from .kit import Pen, arc, circle, rect, ring, rounded, turned

CORNERS = ((1, 1), (1, -1), (-1, 1), (-1, -1))


def fins(p: Pen, profile: list, t: float, m: str, turns: list[float], at: tuple[float, float, float] = (0, 0, 0), b: float = 0) -> Pen:
    """Flat ribs standing on edge. The profile is [distance from the axis, height]; each turn is where one points."""
    return p.ext(profile, t, m, [[at[0] - t / 2 * sin(radians(a)), at[1] + t / 2 * cos(radians(a)), at[2], 90, a, 0] for a in turns], b=b)


def kidneys(n: int, r0: float, r1: float, gap: float, start: float = 0) -> list:
    """n slots around a circle between two radii, `gap` degrees apart."""
    out = []
    for i in range(n):
        a, b = start + 360 / n * i + gap / 2, start + 360 / n * (i + 1) - gap / 2
        out.append(arc(r1, a, b, steps=8) + arc(r0, b, a, steps=8))
    return out


def motor(d: float, h: float, shaft: float, up: float, screws: int, circle_d: float, name: str = "", accent: str = "orange", metal: str = "gunmetal") -> Pen:
    """An outrunner from its mounting face (z = 0) to the top of its bell (z = h), the shaft `up` above that."""
    p, r, k = Pen(), d / 2, h / 8.6
    foot = [q for i in range(screws) for q in arc(1.9, 360 / screws * i - 60, 360 / screws * i + 60, *turned(circle_d / 2, 0, 360 / screws * i), steps=5)]
    p.ext(foot, 1.05 * k, metal, holes=[circle(1.4, *turned(circle_d / 2, 0, 360 / screws * i)) for i in range(screws)], b=0.1)
    p.cyl(5.4, 2.4 * k, metal, (0, 0, 1.0 * k)).cyl(d * 0.6, 0.6, "fr4", (0, 0, 1.45 * k)).box(4.6, 3.4, 0.6, "fr4", (-d * 0.36, 0, 1.45 * k))
    p.box(d * 0.2, 1.9, h * 0.42, "copper", ring(9, d * 0.29, 20, z=2.7 * k), b=0.3).cyl(d * 0.3, h * 0.44, "steel", (0, 0, 2.6 * k))
    p.rev([[r - 0.75, 3.2 * k], [r - 0.1, 3.2 * k], [r, 3.3 * k], [r, 6.2 * k], [r - 0.75, 6.2 * k]], metal)
    p.rev([[r - 0.8, 6.2 * k], [r - 0.12, 6.2 * k], [r - 0.12, 6.55 * k], [r - 0.8, 6.55 * k]], accent)
    p.rev([[r - 0.8, 6.55 * k], [r, 6.55 * k], [r, 7.35 * k], [r - 0.9, 7.6 * k], [r - 0.9, 7.0 * k]], metal)
    p.rev([[r - 0.95, 7.1 * k], [r - 0.95, 7.62 * k], [r * 0.66, h - 0.05], [r * 0.6, h - 0.05], [r * 0.6, 7.6 * k]], accent)
    p.ext(circle(d * 0.62), 1.1 * k, metal, (0, 0, h - 1.1 * k), kidneys(3, d * 0.15, d * 0.265, 42), b=0.15).ext(
        circle(d - 1.8), 0.7 * k, metal, (0, 0, 6.7 * k), kidneys(3, d * 0.15, d * 0.4, 36)
    )
    p.cyl(shaft, up + h - 0.6, "steel", (0, 0, 0.6), b=0.15)
    if name:
        p.text(name, 1.3, "label", [[(r + 0.03) * cos(t), (r + 0.03) * sin(t), 4.75 * k, 90, degrees(t) + 90, 0] for t in (0.0, pi)], wrap=r)
    return p


def blade(r0: float, r1: float, pitch: float, wide: float, way: int, sweep: float = 0.2, thick: float = 1.0) -> list:
    """One propeller blade along x as rings of points. `way` is 1 for counter-clockwise seen from above."""
    out, n = [], 12
    for i in range(n + 1):
        f = i / n
        r = r0 + (r1 - r0) * f
        chord = wide * (0.42 + 1.55 * f - 1.25 * f * f - 0.22 * f**6) * (1 if f < 1 else 0.55)
        t = thick * (1 - 0.55 * f)
        mid = wide * sweep * (2.2 * f * (1 - f) - 0.9 * f * f)
        a = atan2(pitch, 2 * pi * max(r, r1 * 0.22)) if pitch else 0
        ring_ = []
        for k in range(14):
            c = cos(2 * pi * k / 14)
            up = sin(2 * pi * k / 14)
            y, z = c * chord / 2, (0.5 * t * up * (1 - 0.35 * c) + 0.10 * chord * (1 - c * c))
            ring_.append([r, way * (mid + y * cos(a) - z * sin(a)), y * sin(a) + z * cos(a)])
        out.append(ring_)
    return out


def prop(
    d: float,
    pitch_mm: float,
    blades: int = 3,
    way: int = 1,
    m: str = "clear",
    hub: float = 5.6,
    hub_h: float = 4.6,
    wide: float = 0.0,
    thick: float = 1.0,
    slots: bool = True,
) -> Pen:
    """Origin in the blades' plane, on the axis."""
    p, r = Pen(), d / 2
    low = -hub_h * 0.4
    p.ext(circle(hub), hub_h, m, (0, 0, low), [*(kidneys(3, hub * 0.24, hub * 0.38, 30) if slots else []), circle(1.4)], b=0.2)
    if slots:
        p.cyl(hub * 0.9, hub_h * 0.3, m, (0, 0, low))
    return p.loft(blade(hub * 0.36, r, pitch_mm, wide or r * 0.42, way, thick=thick), m, [[0, 0, 0, 0, 0, 360 / blades * i] for i in range(blades)])


PITCH = {"gemfan_1608_3b": 20.3, "gemfan_1811_3b": 27.9, "gemfan_2218_3b": 45.7, "gemfan_45mm_3b": 30.0}  # mm forward per turn, from the names


def _mount(p: Pen, x: float, y: float, screws: int, circle_d: float, m: str, t: float = 1.6) -> None:
    """The disc a motor screws onto, its screws seen from below."""
    at = [turned(circle_d / 2, 0, 360 / screws * i) for i in range(screws)]
    p.ext(circle(circle_d + 5), t, m, (x, y, -t), [circle(3.2), *(circle(1.7, *q) for q in at)], b=0.2)
    p.put(e.screw(1.4, 2.6, 2.6), [[x + a, y + b, -t, 180, 0, 0] for a, b in at])


def _tray(p: Pen, post: float, low: float, m: str, pack: Part | None, slot: float) -> None:
    """The middle of a whoop: a diamond that carries the board on its corners and the pack underneath."""
    k = post + 3.4
    p.ext(
        rounded([[k, 0], [0, k], [-k, 0], [0, -k]], 4),
        1.8,
        m,
        (0, 0, 0),
        [rounded([[post - 4.5, 0], [0, post - 4.5], [-post + 4.5, 0], [0, -post + 4.5]], 2)],
        b=0.2,
    )
    p.box(2.4, 2 * post - 6, 1.8, m, [[-6, 0, 0], [6, 0, 0]])
    if pack and pack.dimensions_mm:
        h, w = pack.dimensions_mm.h + 1.2, max(slot, pack.dimensions_mm.w) + 0.5
        loop = rect(w + 2.4, h + 1.4, 1.6)
        p.ext(loop, 4.0, m, [[x - 2, 0, low - (h + 1.4) / 2 + 1.7, 90, 90, 0] for x in (-11, 11)], [rect(w, h - 1.0, 0.8, 0, -0.1)], b=0.15)


def ring_frame(part: Part, pack: Part | None, m: str) -> Pen:
    """BETAFPV's open whoop frames: a thin ring round each prop on five bent ribs, measured off the maker's pictures (16.2 mm high, 47 mm inside)."""
    p, a, inner = Pen(), part.s.wheelbase_mm / 2 / sqrt(2), part.s.prop_mm / 2 + 1.0
    n, rest = part.s.motor_mount.split("x")
    c, post = float(rest.split("@")[1]), part.s.fc_mount_mm / sqrt(2)
    lo, hi, r = 8.0, 12.8, inner + 0.75
    for x, y in CORNERS:
        at = (x * a, y * a, 0.0)
        p.rev([[inner, lo], [inner + 1.5, lo], [inner + 1.6, hi - 1.6], [inner + 1.2, hi], [inner + 0.2, hi], [inner - 0.1, hi - 1.6]], m, at)
        _mount(p, at[0], at[1], int(n), c, m)
        out = degrees(atan2(y, x))
        rib = [
            [4.4, -1.6],
            [r * 0.62, -1.6],
            [r * 0.86, 0.6],
            [r + 0.5, 6.0],
            [r + 0.5, 9.0],
            [r - 0.7, 9.0],
            [r - 1.2, 6.4],
            [r * 0.8, 1.7],
            [r * 0.6, 0.1],
            [4.4, 0.0],
        ]
        fins(p, rounded(rib, 2.2), 1.7, m, [out + 36 + 72 * i for i in range(5)], at, b=0.2)
        fins(p, rounded([[r - 1.0, 8.4], [r + 0.8, 8.4], [r + 0.2, -3.4], [r - 0.8, -3.4]], 0.6), 2.4, m, [out - 30, out + 30], at, b=0.2)
        inwards = hypot(*at[:2]) - post / sqrt(2)
        fins(p, [[4.4, -1.6], [inwards, -1.6], [inwards, 0.2], [4.4, 0.2]], 2.6, m, [out + 180], at, b=0.2)
    for i in range(4):
        px, py = turned(post, 0, 90 * i)
        p.cyl(5.0, 13.0, m, (px, py, 0), b=0.3, hole=1.4)
        for s in (1, -1):
            cx, cy = turned(a, s * a, 90 * i)
            d = hypot(cx - px, cy - py)
            ux, uy = (cx - px) / d, (cy - py) / d
            t = degrees(atan2(uy, ux))
            p.box(d - r + 0.6, 2.2, 2.6, m, (px + ux * (d - r) / 2, py + uy * (d - r) / 2, lo, 0, 0, t), b=0.2)
        gap = 2 * (a - r)
        p.box(2.2, gap + 0.8, 3.2, m, (*turned(a, 0, 90 * i), lo, 0, 0, 90 * i), b=0.2)
    _tray(p, post, -1.0, m, pack, part.s.battery_slot_mm)
    return p


def duct_frame(part: Part, pack: Part | None, m: str) -> Pen:
    """The Pavo frames: full ducts with a flared lip, three legs under each motor."""
    p, a, inner = Pen(), part.s.wheelbase_mm / 2 / sqrt(2), part.s.prop_mm / 2 + 0.8
    n, rest = part.s.motor_mount.split("x")
    c, post = float(rest.split("@")[1]), part.s.fc_mount_mm / sqrt(2)
    for x, y in CORNERS:
        at = (x * a, y * a, 0.0)
        p.rev(
            [
                [inner, -1.0],
                [inner + 1.2, -1.0],
                [inner + 1.2, 10.8],
                [inner + 2.0, 12.0],
                [inner + 2.0, 13.0],
                [inner + 1.2, 13.4],
                [inner + 0.2, 12.6],
                [inner, 10.8],
            ],
            m,
            at,
        )
        _mount(p, at[0], at[1], int(n), c, m)
        leg = [[4.4, -1.6], [inner + 0.6, -1.0], [inner + 0.6, 3.6], [inner * 0.75, 1.0], [4.4, 0.0]]
        fins(p, leg, 1.8, m, [degrees(atan2(y, x)) + 60 + 120 * i for i in range(3)], at, b=0.2)
    for i in range(4):
        px, py = turned(post, 0, 90 * i)
        p.cyl(5.0, 13.0, m, (px, py, 0), b=0.3, hole=1.6)
        for s in (1, -1):
            cx, cy = turned(a, s * a, 90 * i)
            d = hypot(cx - px, cy - py)
            ux, uy = (cx - px) / d, (cy - py) / d
            long = max(1.0, d - inner)
            p.box(long, 2.4, 9.0, m, (px + ux * long / 2, py + uy * long / 2, 1.0, 0, 0, degrees(atan2(uy, ux))), b=0.2)
        p.box(3.0, 2 * (a - inner - 0.4), 8.0, m, (*turned(a, 0, 90 * i), 2.0, 0, 0, 90 * i), b=0.2)
    _tray(p, post, -1.0, m, pack, part.s.battery_slot_mm)
    return p


def printed_frame(f: fr.Frame, m: str = "#2B2D32") -> Pen:
    """The same numbers as design/guard.py, which draws the solid that gets printed."""
    p, a, tall = Pen(), f.a, fr.HIGH - fr.LOW
    n, hole, c = f.screws
    mid = (f.inner + f.outer) / 2
    star: list = []
    reach = degrees(atan2(sqrt(max(0.0, mid**2 - a**2)), a)) if mid > a else 0.0
    for i in range(4):  # the star between the hoops: four hollow arcs
        cx, cy = turned(a, a, 90 * i)
        star += arc(mid, 270 - reach + 90 * i, 180 + reach + 90 * i, cx, cy, 14)
    slots = [rect(fr.SLOT_L, fr.SLOT_W, fr.SLOT_W / 2.05, 0, s * f.slot(f.pack)) for s in (1, -1)]
    p.ext(star, fr.FLOOR, m, (0, 0, fr.LOW), slots)
    x0, x1 = f.tail
    edge = [min(8.0, a - sqrt(max(0.0, mid**2 - (x + a) ** 2))) for x in (x0 + (x1 - x0) * i / 12 for i in range(13))]
    xs = [x0 + (x1 - x0) * i / 12 for i in range(13)]
    p.ext([[x, y] for x, y in zip(xs, edge, strict=True)] + [[x, -y] for x, y in zip(xs[::-1], edge[::-1], strict=True)], fr.FLOOR, m, (0, 0, fr.LOW))
    seg, half = 2 * pi * f.inner / fr.WINDOWS, fr.WINDOW / sqrt(2)
    line = [[seg * (i / 6 - 0.5), 0] for i in range(7)] + [[seg * (0.5 - i / 6), tall] for i in range(7)]
    for x, y in CORNERS:
        at = (x * a, y * a)
        cut = f.windows(x, y)
        for open_, turns in ((True, cut), (False, [t for t in (360 / fr.WINDOWS * (k + 0.5) for k in range(fr.WINDOWS)) if t not in cut])):
            if turns:
                window = [[[half, tall / 2], [0, tall / 2 + half], [-half, tall / 2], [0, tall / 2 - half]]] if open_ else []
                p.ext(line, fr.WALL, m, [[*at, fr.LOW, 0, 0, t] for t in turns], window)
                p.shapes[-1]["wrap"] = round(f.inner, 3)
        p.ext(circle(2 * f.disc), fr.FLOOR, m, (*at, fr.LOW), [circle(5), *(circle(hole, *turned(c, 0, 360 / n * k + 60)) for k in range(n))])
        p.put(
            e.screw(1.4 if n == 3 else 2.0, 3, 2.6),
            [[at[0] + q[0], at[1] + q[1], fr.LOW, 180, 0, 0] for q in (turned(c, 0, 360 / n * k + 60) for k in range(n))],
        )
        turn = [degrees(atan2(-y, -x)) + 360 / fr.RIBS * k for k in range(fr.RIBS)]
        rib = [[f.disc - 0.6, 0], [mid, 0], [mid, fr.RIB_H], [fr.CAN, fr.RIB_H], [fr.CAN, fr.FLOOR], [f.disc - 0.6, fr.FLOOR]]
        fins(p, rib, fr.RIB_W, m, turn, (*at, fr.LOW))
    p.cyl(2 * fr.POST_R, tall, m, [[*turned(f.post, 0, 90 * i), fr.LOW] for i in range(4)], hole=fr.SCREW)
    return p


def strap(w: float, h: float, wide: float = 9.0) -> Pen:
    """A hook-and-loop band round the pack, its top at z = 0, running along y."""
    o = rect(w + 2.6, h + 2.8, 2.6)
    return Pen().ext(o, wide, "rubber", (-wide / 2, 0, -h / 2, 90, 90, 0), [rect(w + 0.6, h + 0.8, 1.8)], b=0.2)


WRAP = {
    "BETAFPV": ("wrap_black", "wrap_orange"),
    "Gaoneng": ("wrap_black", "wrap_yellow"),
    "GNB": ("wrap_black", "wrap_yellow"),
    "HRB": ("wrap_blue", "label"),
    "Admiral": ("wrap_blue", "label"),
    "Flywoo": ("wrap_grey", "label"),
}


def pack(part: Part) -> Pen:
    """A battery along x, the leads leaving at +x. Bottom at z = 0."""
    d, s = part.dimensions_mm, part.s
    assert d
    main, second = WRAP.get(part.manufacturer, ("wrap_grey", "label"))
    p, round_ = Pen(), "ion" in s.chemistry.lower()
    if round_:  # 18650 cells side by side
        o = [q for q in arc(d.h / 2, 90, 270, -(d.w - d.h) / 2, 0)] + arc(d.h / 2, -90, 90, (d.w - d.h) / 2, 0)
    else:
        o = rect(d.w, d.h, min(2.2, d.h * 0.3))
    at = (-d.l / 2, 0, d.h / 2, 90, 90, 0)
    p.ext(o, d.l * 0.96, main, at, b=0.8)
    p.ext([[x * 1.004, y * 1.01] for x, y in o], d.l * 0.16, second, (-d.l * 0.36, 0, d.h / 2, 90, 90, 0), b=0)
    p.ext([[x * 0.86, y * 0.84] for x, y in o], d.l * 0.04, "#C79A3B", (d.l * 0.455, 0, d.h / 2, 90, 90, 0))
    big = min(d.h, d.w) * 0.42
    words, kind = f"{s.cells}S  {s.capacity_mah:g} mAh", f"{s.cells * s.v_nom_cell:.1f} V  {s.chemistry}"
    for side in (1, -1):
        p.text(words, min(big, d.l * 0.075), "label", (d.l * 0.08, -side * (d.w / 2 + 0.05), d.h * 0.6, 90, 0 if side > 0 else 180, 0)).text(
            kind, min(big, d.l * 0.075) * 0.55, "label", (d.l * 0.08, -side * (d.w / 2 + 0.05), d.h * 0.28, 90, 0 if side > 0 else 180, 0)
        )
    flat = min(d.w * 0.34, d.l * 0.08)
    p.text(words, flat, "label", [[d.l * 0.08, 0, d.h + 0.06], [d.l * 0.08, 0, -0.06, 180, 0, 0]])
    return p


def xt(size: int, m: str = "yellow") -> Pen:
    """One half of an XT30 or XT60 along x: the wires at x = 0, the face at x = its length."""
    w, h, t = {30: (10.2, 5.4, 12.0), 60: (16.0, 8.2, 16.0)}[size]
    o = [[w / 2, h / 2], [-w / 2 + h * 0.35, h / 2], [-w / 2, h * 0.15], [-w / 2, -h * 0.15], [-w / 2 + h * 0.35, -h / 2], [w / 2, -h / 2]]
    p = Pen().ext(o, t, m, (0, 0, 0, 90, 90, 0), b=0.3)
    return p.ext([[x * 1.05, y * 1.08] for x, y in o], t * 0.22, m, (0, 0, 0, 90, 90, 0), b=0.2)


def bt20(m: str = "white") -> Pen:
    return Pen().box(9.0, 5.6, 3.2, m, (4.5, 0, -1.6), b=0.3).box(4.0, 4.6, 2.4, m, (10.5, 0, -1.2), b=0.2)


def balance(n: int) -> Pen:
    """JST XH plug along x."""
    w = 2.5 * n + 2.4
    return Pen().box(6.6, w, 5.0, "nylon", (3.3, 0, -2.5), b=0.3).box(3.0, w - 1.6, 3.6, "nylon", (8.0, 0, -1.8), b=0.2)


# ------------------------------------------------------------------ whole drones. Origin: the middle of the frame


def crazyflie(part: Part) -> Pen:
    p = Pen()
    k = 1.0
    for i, m in enumerate(("satin", "mask_black", "gold", "wrap_grey", "alu", "mask_black", "clear")):
        p.mesh(f"cf2/part_{i}", m, (0, 0, -4), size=k)
    return p


def _guard_arc(p: Pen, x: float, y: float, r: float, m: str, z: float) -> None:
    """The brushless Crazyflie's guard: two bands round the outer half of a prop, joined at the ends."""
    out = degrees(atan2(y, x))
    for dz in (0.0, 7.0):
        p.tube([[x + r * cos(radians(out + t)), y + r * sin(radians(out + t)), z + dz] for t in range(-95, 96, 10)], 1.9, m)
    for t in (-95, -32, 32, 95):
        cx, cy = x + r * cos(radians(out + t)), y + r * sin(radians(out + t))
        p.tube([[cx, cy, z], [cx, cy, z + 7]], 1.9, m, sharp=True)
    for t in (-28, 28):
        p.tube(
            [
                [x + 4 * cos(radians(out + t)), y + 4 * sin(radians(out + t)), z - 8],
                [x + r * 0.7 * cos(radians(out + t)), y + r * 0.7 * sin(radians(out + t)), z - 7],
                [x + r * cos(radians(out + t)), y + r * sin(radians(out + t)), z],
            ],
            1.8,
            m,
        )


def crazyflie_brushless(part: Part) -> Pen:
    p, a = Pen(), part.s.rotor_span_mm / 2 / sqrt(2)
    arm: list = []
    for i in range(4):  # a square middle with four arms on its corners, one board
        arm += [turned(12, -17, 90 * i), turned(16, -13, 90 * i), turned(17, 9, 90 * i)]
        arm += [
            turned(a - 1.6, a - 6.2, 90 * i),
            turned(a + 4.0, a - 1.0, 90 * i),
            turned(a + 4.0, a + 4.0, 90 * i),
            turned(a - 1.0, a + 4.0, 90 * i),
            turned(a - 6.2, a - 1.6, 90 * i),
        ]
    p.ext(rounded(arm, 2.2), 1.6, "mask_black", (0, 0, 0))
    p.put(e.qfn(7.0), (-3, 4, 1.6)).put(e.qfn(5.0), (6, -5, 1.6)).put(e.qfn(3.0), [[0, -8, 1.6], [9, 6, 1.6], [-10, -6, 1.6]]).put(
        e.header(10, up=8, down=5), [[0, 11.0, 1.6], [0, -11.0, 1.6]]
    )
    p.put(e.usb_c(), (-17, 0, 1.6, 0, 0, 90)).put(e.sh(3), [[*turned(21, 21, 90 * i), 1.6, 0, 0, 90 * i - 45] for i in range(4)])
    p.box(33, 20, 7.5, "wrap_grey", (0, 0, 5.2), b=0.8).text("350 mAh", 3.0, "dark", (0, 0, 12.75)).tube(
        [[-16, 4, 9], [-20, 5, 8], [-20, 9, 4], [-15, 11, 3]], 1.2, "red"
    ).tube([[-16, 2, 9], [-21, 3, 7], [-21, 8, 3.6], [-15, 9, 3]], 1.2, "black")
    can = motor(10.4, 7.6, 1.0, 3.5, 3, 6.6, accent="gunmetal")
    for i, (x, y) in enumerate(CORNERS):
        p.put(can, (x * a, y * a, 1.6))
        way = 1 if i in (1, 2) else -1
        p.put(prop(part.s.prop_mm, 32, 2, way, "#86E05A", hub=5.0, hub_h=4.0, slots=False), (x * a, y * a, 11.2, 0, 0, 25 + 60 * i))
        if part.s.guards:
            _guard_arc(p, x * a, y * a, part.s.prop_mm / 2 + 3.2, "satin", 9.0)
            fins(p, [[2, -6], [4, -7], [6, 0], [3, 0]], 2.2, "satin", [degrees(atan2(y, x))], (x * a, y * a, 0))
    return p


def stampfly(part: Part) -> Pen:
    p, a = Pen(), part.s.rotor_span_mm / 2 / sqrt(2)
    r = part.s.prop_mm / 2 + 1.0
    p.ext(rounded([[19, 8], [9, 16], [-9, 16], [-21, 7], [-34, 6], [-34, -6], [-21, -7], [-9, -16], [9, -16], [19, -8]], 3), 1.6, "mask_black", (0, 0, 0))
    for i, (x, y) in enumerate(CORNERS):
        at = (x * a, y * a, 0.0)
        p.rev([[r, 2], [r + 0.8, 2], [r + 0.9, 13], [r + 0.4, 14], [r - 0.2, 13.4]], "clear", at).cyl(7.4, 16.5, "white", (at[0], at[1], -7.0), b=0.4).cyl(
            1.0, 5, "steel", (at[0], at[1], 9)
        )
        fins(
            p,
            rounded([[3.4, -5], [r * 0.7, -3], [r + 0.4, 3], [r + 0.4, 6], [r - 0.6, 5], [r * 0.6, 0], [3.4, 0]], 1),
            1.4,
            "clear",
            [120 * k + 60 * i for k in range(3)],
            at,
        )
        p.put(prop(part.s.prop_mm, 18, 4, 1 if i in (1, 2) else -1, "#E8573C", hub=5.0, hub_h=4.2, wide=7.4, thick=0.8, slots=False), (at[0], at[1], 11.4))
        p.tube([[at[0] * 0.88, at[1] * 0.88, -6.4], [at[0] * 0.6, at[1] * 0.6, -4], [at[0] * 0.4, at[1] * 0.4, -1]], 1.0, "blue" if i % 2 else "red")
    p.box(24, 18, 1.2, "pla_orange", (0, 0, 4.6), r=1.0).cyl(1.0, 3.2, "gold", [[2.0 * k - 10, s * 8, 1.4] for k in range(11) for s in (1, -1)]).box(
        18.5, 13.5, 1.6, "white", (0.4, 0, 5.8), r=0.6, b=0.2
    ).text("STAMP S3A", 2.0, "dark", (0.4, 1.2, 7.42)).text("ESP32-S3", 1.5, "dark", (0.4, -2.0, 7.42))
    p.put(e.usb_c(), (12.0, 0, 5.6, 0, 0, -90)).cyl(4.6, 1.0, "blue", [[15, 9, 1.6], [15, -9, 1.6], [-13, 11, 1.6], [-13, -11, 1.6]]).box(
        6, 9, 6.0, "red", (-16.6, 0, 1.6), b=0.3
    )
    return p.box(46, 11.5, 6.6, "wrap_black", (-2, 0, -8.0), b=0.8).box(8, 11.7, 6.8, "green", (-14, 0, -8.1)).box(6, 6, 2.2, "black", (12, 0, -2.2), b=0.1)


def x500(part: Part) -> Pen:
    """The open model has its origin 25 mm under the plate the motors stand on."""
    p, z = Pen(), -25.0
    look = {
        "LandingFoam": "rubber",
        "LandingRubber": "rubber",
        "CarbonFiber": "carbon",
        "Metal": "alu",
        "RailsRubber": "rubber",
        "FMUK66": "black",
        "RailsAntennaHolder": "black",
        "LandingPlastic": "satin",
        "FMURubber": "rubber",
    }
    for k, m in look.items():
        p.mesh(f"x500/frame_{k}", m, (0, 0, z + 25, 0, 0, 180))
    for i, (x, y) in enumerate(CORNERS):
        at = (174.0 * x, 174.0 * y)
        p.mesh("x500/motor_base", "gunmetal", (*at, z + 32, 0, 0, -26)).mesh("x500/bell", "gunmetal", (*at, z + 28)).mesh(
            "x500/bell_ring", "satin", (*at, z + 28)
        )
        turn = 35 + 80 * i
        ox, oy = turned(-22, -146.385, turn)
        p.mesh("x500/prop_ccw" if i in (1, 2) else "x500/prop_cw", "satin", (at[0] + ox, at[1] + oy, z + 44, 0, 0, turn), size=0.84615)
    return p


# ------------------------------------------------------------------ planes


def _wing(span: float, root: float, tip: float, sweep: float, rise: float, t: float = 0.11, half: int = 1, stations: tuple = (0, 0.34, 0.8, 0.95, 1.0)) -> list:
    """Half a wing towards y * half. x = 0 is the leading edge at the root, forward is +x."""
    foil = [
        (1, 0),
        (0.7, 0.045),
        (0.4, 0.078),
        (0.2, 0.08),
        (0.07, 0.055),
        (0.015, 0.025),
        (0, 0),
        (0.015, -0.015),
        (0.07, -0.025),
        (0.25, -0.03),
        (0.6, -0.02),
    ]
    out = []
    for f in stations:
        c = (root + (tip - root) * f) * (1 if f < 0.96 else 0.62)
        out.append(
            [
                [-(sweep * f + (root + (tip - root) * f - c) * 0.5) - q * c, half * span / 2 * f, rise * f + z * c * t / 0.11 * (1 if f < 1 else 0.3)]
                for q, z in foil
            ]
        )
    return out


def ranger(part: Part) -> Pen:
    """HEEWING's T1 Ranger, proportions measured off the maker's side and front pictures. Nose at +x."""
    p, span, nose = Pen(), part.s.wingspan_mm, part.s.length_mm * 0.31
    pod = [
        (0, 24, 26, 2),
        (18, 58, 56, 0),
        (60, 80, 76, 0),
        (110, 86, 84, 0),
        (150, 86, 86, 0),
        (215, 72, 72, 5),
        (280, 44, 44, 14),
        (326, 24, 24, 21),
    ]  # from the nose: width, height, middle

    def cut(w: float, h: float, z: float, x: float) -> list:
        return [[nose - x, a, b + z] for a, b in rect(w, h, min(w, h) * 0.36, steps=5)]

    def bay(w: float, h: float, z: float, x: float) -> list:
        """The same section with the lid off and room inside."""
        o = [q for q in rect(w, h, min(w, h) * 0.36, steps=5) if q[1] <= h * 0.27]
        o.sort(key=lambda q: atan2(q[0], h * 0.27 + 1e-6 - q[1]))
        i = [[a * (1 - 16 / w), b * (1 - 16 / h) if b < 0 else b] for a, b in o]
        return [[nose - x, a, b + z] for a, b in o + i[::-1]]

    def at(x: float) -> tuple[float, float, float]:
        k = next(i for i in range(len(pod) - 1) if pod[i][0] <= x <= pod[i + 1][0])
        f = (x - pod[k][0]) / (pod[k + 1][0] - pod[k][0])
        return tuple(pod[k][j] + f * (pod[k + 1][j] - pod[k][j]) for j in (1, 2, 3))  # type: ignore[return-value]

    p.loft([cut(*at(x), x) for x in (0, 6, 18, 38, 56)], "epp_black").loft([bay(*at(x), x) for x in (56, 80, 110, 150, 190, 212)], "epp").loft(
        [cut(*at(x), x) for x in (212, 240, 280, 326)], "epp"
    )
    p.cyl(17, 8, "glass", (nose - 3, 0, 4, 0, 90, 0))
    for s in (1, -1):
        p.loft(_wing(span - 40, 152, 88, 34, 6, half=s), "epp", (nose - 128, s * 20, 6))
        y = s * span * 0.182
        p.box(74, 24, 17, "black", (nose - 118, y, 4), r=6, b=2).put(motor(27, 20, 3, 9, 4, 16, accent="red", metal="satin"), (nose - 82, y, 13, 0, 90, 0))
        p.put(prop(152, 76, 3, s, "satin", hub=13, hub_h=9, wide=17, thick=2.6, slots=False), (nose - 52, y, 13, 0, 90, 0))
        p.loft(_wing(212, 104, 66, 30, 0, 0.075, s), "epp_black", (nose - 545, 0, 20))
        p.box(20, 11, 9, "satin", (nose - 222, s * 150, -4), b=0.6)
    p.ext(rounded([[2, 0], [-88, 0], [-118, 112], [-66, 112]], 7), 9, "epp_black", (nose - 470, 4.5, 24, 90, 0, 0), b=2.2)
    p.cyl(11, 180, "carbon", (nose - 505, 0, 21, 0, 90, 0)).rev([[6, 0], [11, 0], [13, 14], [13, 20], [6, 20]], "red", (nose - 348, 0, 21, 0, 90, 0)).box(
        74, 26, 18, "black", (nose - 512, 0, 12), r=8, b=3
    )
    return p
