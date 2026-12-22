"""What sits on circuit boards: chips, plugs, sockets, coils, cans. Sizes are the ones in the makers' data sheets for each package."""

from __future__ import annotations

from collections.abc import Sequence

from .kit import Path, Pen, circle, rect, ring

MASK = {
    "black": "mask_black",
    "green": "mask_green",
    "blue": "mask_blue",
    "white": "mask_white",
    "red": "mask_red",
    "yellow": "mask_yellow",
    "purple": "mask_purple",
}


def bare(o: Path, t: float, color: str = "black", holes: Sequence[Path] = (), drills: Sequence[tuple[float, float, float, float]] = ()) -> Pen:
    """A board with its top at z = t. `drills` are plated holes: x, y, drill, copper ring."""
    p = Pen()
    p.ext(o, t, MASK[color], holes=[*holes, *(circle(d, x, y) for x, y, d, _ in drills)], b=0)
    for x, y, d, c in drills:
        p.ext(circle(c), t + 0.08, "gold", (x, y, -0.04), [circle(d)])
    return p


def pins(xy: Sequence[tuple[float, float]], drill: float = 1.0, pad: float = 1.7) -> list[tuple[float, float, float, float]]:
    return [(x, y, drill, pad) for x, y in xy]


def qfp(size: float, h: float = 1.0, legs: int = 16, pitch: float = 0.5) -> Pen:
    """A chip with legs on four sides."""
    p = Pen()
    body = size - 1.6
    p.box(body, body, h - 0.1, "chip", (0, 0, 0.1), b=0.12)
    p.cyl(0.5, 0.02, "dark", (-body / 2 + 0.8, body / 2 - 0.8, h))
    side = [[(i - (legs - 1) / 2) * pitch, size / 2 - 0.45] for i in range(legs)]
    leg = Pen().box(pitch * 0.45, 0.95, 0.15, "tin").box(pitch * 0.45, 0.15, h * 0.5, "tin", (0, -0.4, 0))
    p.put(
        leg,
        [[x if a % 180 == 0 else (-y if a == 90 else y), (y if a == 0 else -y) if a % 180 == 0 else x, 0, 0, 0, a] for a in (0, 90, 180, 270) for x, y in side],
    )
    return p


def qfn(w: float, h: float | None = None, t: float = 0.8, dot: bool = True) -> Pen:
    h = h or w
    p = Pen().box(w, h, t, "chip", b=0.06)
    p.box(w + 0.12, h * 0.86, 0.18, "tin").box(w * 0.86, h + 0.12, 0.18, "tin")
    if dot:
        p.cyl(0.4, 0.02, "grey", (-w / 2 + 0.6, h / 2 - 0.6, t))
    return p


def soic(w: float, length: float, legs: int, h: float = 1.4, pitch: float = 1.27) -> Pen:
    """Legs along the two long sides. `w` is tip to tip."""
    p = Pen().box(w - 2 * 1.0, length, h - 0.1, "chip", (0, 0, 0.1), b=0.12)
    at = [[s * (w / 2 - 0.55), (i - (legs / 2 - 1) / 2) * pitch, 0] for s in (1, -1) for i in range(legs // 2)]
    p.box(1.1, pitch * 0.35, 0.2, "tin", at)
    return p.cyl(0.5, 0.02, "grey", (-(w / 2 - 1.6), length / 2 - 0.7, h))


def small(kind: str = "0402") -> Pen:
    """A resistor or a ceramic capacitor."""
    w, h, t = {"0402": (1.0, 0.5, 0.45), "0603": (1.6, 0.8, 0.75), "0805": (2.0, 1.25, 1.0), "1206": (3.2, 1.6, 1.1)}[kind]
    return Pen().box(w * 0.62, h * 0.96, t * 0.96, "ceramic").box(w * 0.24, h, t, "tin", [[w * 0.38, 0, 0], [-w * 0.38, 0, 0]], b=0.04)


def resistor(kind: str = "0402") -> Pen:
    w, h, t = {"0402": (1.0, 0.5, 0.35), "0603": (1.6, 0.8, 0.45), "0805": (2.0, 1.25, 0.5)}[kind]
    return Pen().box(w * 0.7, h, t, "resistor").box(w * 0.2, h, t * 0.95, "tin", [[w * 0.4, 0, 0], [-w * 0.4, 0, 0]])


def coil(w: float, h: float, code: str = "") -> Pen:
    p = Pen().box(w, w, h - 0.1, "ferrite", (0, 0, 0.1), r=w * 0.12, b=0.25).box(w * 0.5, w + 0.3, 0.3, "tin")
    return p.text(code, w * 0.3, "label", (0, 0, h + 0.02))


def shunt(w: float = 6.3, h: float = 3.1, code: str = "R001") -> Pen:
    p = Pen().box(w * 0.55, h, 0.7, "black").box(w * 0.24, h, 0.6, "tin", [[w * 0.38, 0, 0], [-w * 0.38, 0, 0]])
    return p.text(code, h * 0.35, "label", (0, 0, 0.72))


def can(d: float, h: float) -> Pen:
    """An electrolytic capacitor, surface mounted."""
    p = Pen().box(d + 0.3, d + 0.3, 0.9, "black", r=0.6)
    r = d / 2
    p.rev([[0, 0.9], [r, 0.9], [r, 1.6], [r - 0.25, 1.9], [r, 2.2], [r, h - 0.3], [r - 0.3, h], [0, h]], "alu")
    seg = [[x, y] for x, y in rect(d, d, r) if x > d * 0.27]
    return p.ext(seg, 0.03, "black", (0, 0, h))


def led(m: str = "led") -> Pen:
    return Pen().box(1.6, 0.8, 0.3, "white").box(0.9, 0.7, 0.55, m, b=0.08)


def button(w: float = 3.0, h: float = 2.5, t: float = 1.5) -> Pen:
    return Pen().box(w, h, t * 0.7, "tin", b=0.1).cyl(min(w, h) * 0.5, t, "black", b=0.1)


def usb_c() -> Pen:
    """Opening towards +y, the mouth 1 mm over the edge at y = 0."""
    p, shell = Pen(), rect(8.94, 3.2, 1.55)
    p.ext(shell, 0.4, "tin", (0, 1.0, 1.65, 90, 0, 0), [rect(8.3, 2.56, 1.25)])
    p.ext(shell, 6.0, "tin", (0, 0.6 + 1.0 - 0.6, 1.65, 90, 0, 0), [rect(8.3, 2.56, 1.25)])
    p.ext(rect(8.3, 2.56, 1.25), 0.3, "black", (0, -3.4, 1.65, 90, 0, 0))
    return p.box(6.6, 4.2, 0.7, "black", (0, -1.4, 1.3))


def micro_usb() -> Pen:
    p, o = Pen(), [[3.75, 1.35], [-3.75, 1.35], [-3.75, 0.2], [-2.7, -1.35], [2.7, -1.35], [3.75, 0.2]]
    return p.ext(o, 5.0, "tin", (0, 1.0, 1.4, 90, 0, 0), [[[x * 0.9, y * 0.8] for x, y in o]]).box(5.2, 3.6, 0.5, "black", (0, -1.6, 1.3))


def sh(n: int, up: bool = False) -> Pen:
    """JST SH, 1 mm pitch, the cable leaving towards +y (or upwards)."""
    p, w = Pen(), n + 2.0
    if up:
        p.ext(rect(w, 2.9), 4.25, "nylon", holes=[rect(w - 0.8, 1.9, y=0.1)]).box(w, 2.9, 1.2, "nylon")
        return p.box(0.25, 0.25, 2.2, "gold", [[i - (n - 1) / 2, 0, 1.2] for i in range(n)])
    p.box(w, 4.25, 0.5, "nylon", (0, -2.1, 0)).box(w, 4.25, 0.5, "nylon", (0, -2.1, 2.4)).box(w, 0.9, 2.9, "nylon", (0, -3.78, 0))
    p.box(0.6, 4.25, 2.9, "nylon", [[s * (w / 2 - 0.3), -2.1, 0] for s in (1, -1)])
    return p.box(0.25, 3.2, 0.25, "gold", [[i - (n - 1) / 2, -2.2, 1.3] for i in range(n)]).box(
        0.3, 0.8, 0.2, "tin", [[i - (n - 1) / 2, -4.5, 0] for i in range(n)]
    )


def sh_plug(n: int) -> Pen:
    """The cable's half, its nose at y = 0 and the wires leaving at y = 5."""
    p, w = Pen(), n + 1.0
    return p.box(w, 5.0, 1.75, "nylon", (0, 2.5, 0.55), b=0.12).box(w - 0.8, 0.5, 0.35, "nylon", (0, 3.6, 2.3))


def xh(n: int) -> Pen:
    """JST XH, 2.5 mm pitch, upright, the open side towards -y."""
    w = 2.5 * (n - 1) + 4.9
    p = Pen().ext(rect(w, 5.75), 7.0, "nylon", holes=[rect(w - 1.6, 4.2, y=0.1)]).box(w, 5.75, 1.6, "nylon")
    return p.box(0.64, 0.64, 7.6, "tin", [[2.5 * (i - (n - 1) / 2), 0.3, -2.5] for i in range(n)])


def xh_plug(n: int) -> Pen:
    w = 2.5 * (n - 1) + 4.0
    return Pen().box(w, 4.0, 9.8, "nylon", (0, 0.1, 2.0), b=0.2)


def screw_terminal(n: int, pitch: float = 5.0, m: str = "green") -> Pen:
    """Wires go in at -y."""
    p, w = Pen(), n * pitch
    body = [[4.0, 0], [-4.0, 0], [-4.0, 6.5], [-2.6, 10.0], [2.6, 10.0], [4.0, 6.5]]
    p.ext(body, w, m, (-w / 2, 0, 0, 90, 90, 0), b=0.15)
    for i in range(n):
        x = (i - (n - 1) / 2) * pitch
        p.cyl(3.6, 0.6, "steel", (x, 0, 9.6)).box(3.0, 0.5, 0.2, "dark", (x, 0, 10.2, 0, 0, 35))
        p.box(3.2, 3.2, 0.3, "dark", (x, -3.9, 2.8, 90, 0, 0)).box(2.3, 2.3, 0.3, "steel", (x, -3.95, 2.8, 90, 0, 0))
    return p


def header(n: int, rows: int = 1, pitch: float = 2.54, up: float = 6.0, down: float = 3.0, m: str = "black") -> Pen:
    """Pins along x. The plastic stands on z = 0."""
    p, at = Pen(), [[pitch * (i - (n - 1) / 2), pitch * (j - (rows - 1) / 2), 0] for i in range(n) for j in range(rows)]
    p.box(2.4, 2.4, 2.5, m, at, b=0.3)
    return p.box(0.64, 0.64, 2.5 + up + down, "gold", [[x, y, -down] for x, y, _ in at])


def socket(n: int, pitch: float = 2.54, h: float = 8.5) -> Pen:
    p = Pen().box(n * pitch, 2.5, h, "black", b=0.15)
    return p.box(1.0, 1.0, 0.05, "dark", [[pitch * (i - (n - 1) / 2), 0, h] for i in range(n)])


def castles(xy: Sequence[tuple[float, float]], w: float, t: float) -> Pen:
    """Half holes on the left and right edge, with their pads."""
    p = Pen()
    p.box(w, 1.5, t + 0.08, "gold", [[x - (0.3 if x > 0 else -0.3), y, -0.04] for x, y in xy], r=0.5)
    return p


def shield(w: float, h: float, t: float, line: Sequence[str] = (), z: float = 1.0) -> Pen:
    p = Pen().box(w, h, t, "tin", b=0.18, r=0.4)
    for i, s in enumerate(line):
        p.text(s, z, "dark", (0, (len(line) - 1) * z * 0.7 - i * z * 1.4, t + 0.02))
    return p


def standoffs(at: Sequence[Sequence[float]], h: float, m: str = "brass", d: float = 5.0) -> Pen:
    six = [[x, y] for x, y, *_ in ring(6, d / 2 / 0.866, 30)]
    return Pen().ext(six, h, m, at)


def screw(d: float, h: float, head: float = 0, m: str = "steel") -> Pen:
    """Head up, its underside at z = 0."""
    head = head or d * 1.85
    return Pen().ext(circle(head), d * 0.6, m, holes=[rect(d * 0.5, d * 0.5, d * 0.12)], b=0.1).cyl(head * 0.8, d * 0.2, m).cyl(d, h, m, (0, 0, -h))


def rings4(a: float, drill: float = 2.2, pad: float = 4.0) -> list[tuple[float, float, float, float]]:
    return [(x * a, y * a, drill, pad) for x in (1, -1) for y in (1, -1)]
