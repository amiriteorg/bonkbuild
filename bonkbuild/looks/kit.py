"""The few shapes every model is made of. The web page and the CAD export both read them, so they show the same thing.

A shape is a small dict. "k" says what it is, "m" which material, "at" where it goes: one or more placements of three numbers
(mm) or six (mm, then degrees about x, y and z, in that order, each about the axes the last one left).

    ext   an outline "o" with holes "h", "t" thick, edges broken by "b"
    rev   a profile "p" of [radius, height], turned about z
    loft  a skin over rings "r" of equal length, with flat ends
    tube  a round wire "d" thick along the points "p"
    text  "s" printed "z" mm high, flat on the surface, or bent round a radius "wrap"
    mesh  "n", one of the open models in web/models
    tri   triangles: corners "v", three numbers each, and faces "f"
    set   other shapes "s", placed together
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from math import asin, atan2, cos, degrees, hypot, pi, radians, sin

Point = Sequence[float]
Path = dict | list

# name: (colour, roughness, metalness, *(opacity or pattern))
MATERIALS: dict[str, tuple] = {
    "black": (0x17181B, 0.55, 0),
    "satin": (0x202226, 0.38, 0),
    "dark": (0x2B2D32, 0.6, 0),
    "grey": (0x6B6F76, 0.6, 0),
    "white": (0xECECE8, 0.5, 0),
    "pa_black": (0x1B1C1F, 0.72, 0),
    "rubber": (0x1D1D1F, 0.92, 0),
    "red": (0xB3201F, 0.45, 0),
    "blue": (0x2255B8, 0.45, 0),
    "orange": (0xE8641B, 0.45, 0),
    "yellow": (0xF2C21A, 0.45, 0),
    "green": (0x2C8C4A, 0.45, 0),
    "steel": (0xC4C7CC, 0.28, 1),
    "brass": (0xD2A94C, 0.3, 1),
    "gold": (0xE3B95B, 0.28, 1),
    "copper": (0xB8673A, 0.35, 1),
    "tin": (0xD5D7DA, 0.35, 1),
    "gunmetal": (0x3B3E45, 0.34, 0.85),
    "alu": (0xD9DBDE, 0.4, 1),
    "chip": (0x1C1D20, 0.5, 0),
    "resistor": (0x15161A, 0.4, 0),
    "ceramic": (0xB59A76, 0.55, 0),
    "ferrite": (0x3A3B3F, 0.7, 0),
    "fr4": (0xB9A66B, 0.7, 0),
    "led": (0xF4F1DC, 0.3, 0),
    "mask_black": (0x1A1B1E, 0.42, 0),
    "mask_green": (0x0F5A30, 0.42, 0),
    "mask_blue": (0x17408B, 0.42, 0),
    "mask_white": (0xEFEFEA, 0.45, 0),
    "mask_red": (0xA31A20, 0.42, 0),
    "mask_yellow": (0xE1B414, 0.45, 0),
    "mask_purple": (0x4B1D68, 0.42, 0),
    "nylon": (0xE9E6DC, 0.5, 0),
    "clear_blue": (0xBFD9F2, 0.18, 0, 0.55),
    "clear": (0xF2F5F7, 0.15, 0, 0.45),
    "glass": (0x0B0E14, 0.08, 0.2),
    "epp": (0x54585E, 0.95, 0, "foam"),
    "epp_black": (0x1E1F22, 0.95, 0, "foam"),
    "carbon": (0x26282C, 0.35, 0.1, "carbon"),
    "wrap_black": (0x1A1B1F, 0.32, 0),
    "wrap_blue": (0x1B63C5, 0.3, 0),
    "wrap_grey": (0x8B9099, 0.35, 0),
    "wrap_orange": (0xE96A1C, 0.32, 0),
    "wrap_yellow": (0xEAC21C, 0.32, 0),
    "label": (0xE8E8E6, 0.45, 0),
    "pla_white": (0xF0EFEA, 0.6, 0),
    "pla_orange": (0xEE7B1E, 0.55, 0),
    "acrylic": (0x16171A, 0.12, 0),
    "foam": (0x3A3B3E, 0.98, 0, "foam"),
    "payload": (0xF0805C, 0.6, 0),
    "tread": (0x232326, 0.9, 0),
    "plywood": (0xE2C294, 0.7, 0, "wood"),
    "pine": (0xE8C78E, 0.7, 0, "wood"),
}


def rgb(m: str) -> tuple[int, int, int]:
    v = int(m[1:7], 16) if m.startswith("#") else MATERIALS[m][0]
    return v >> 16, v >> 8 & 255, v & 255


def circle(d: float, x: float = 0, y: float = 0) -> dict:
    return {"c": [x, y, d / 2]}


def rect(w: float, h: float, r: float = 0, x: float = 0, y: float = 0, steps: int = 6) -> list[list[float]]:
    """A rectangle `w` along x and `h` along y, corners rounded by `r`."""
    a, b = w / 2, h / 2
    r = min(r, a * 0.999, b * 0.999)
    if r <= 0:
        return [[x + a, y + b], [x - a, y + b], [x - a, y - b], [x + a, y - b]]
    out = []
    for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
        for k in range(steps + 1):
            t = (i + k / steps) * pi / 2
            out.append([x + sx * (a - r) + r * cos(t), y + sy * (b - r) + r * sin(t)])
    return out


def rounded(points: Sequence[Point], r: float, steps: int = 5) -> list[list[float]]:
    """Any outline with its corners rounded by about `r`."""
    out, n = [], len(points)
    for i in range(n):
        p, q, s = points[i - 1], points[i], points[(i + 1) % n]
        a, b = hypot(p[0] - q[0], p[1] - q[1]) or 1, hypot(s[0] - q[0], s[1] - q[1]) or 1
        k = min(r, a / 2.05, b / 2.05)
        u, v = [q[j] + (p[j] - q[j]) * k / a for j in (0, 1)], [q[j] + (s[j] - q[j]) * k / b for j in (0, 1)]
        for t in (j / steps for j in range(steps + 1)):
            out.append([(1 - t) ** 2 * u[j] + 2 * t * (1 - t) * q[j] + t * t * v[j] for j in (0, 1)])
    return out


def arc(r: float, a0: float, a1: float, x: float = 0, y: float = 0, steps: int = 12) -> list[list[float]]:
    return [[x + r * cos(radians(a0 + (a1 - a0) * i / steps)), y + r * sin(radians(a0 + (a1 - a0) * i / steps))] for i in range(steps + 1)]


def ring(n: int, r: float, start: float = 0, face: bool = True, z: float = 0) -> list[list[float]]:
    """Placements around a circle. With `face`, each one turned to look outwards."""
    out = []
    for i in range(n):
        t = start + 360 * i / n
        out.append([r * cos(radians(t)), r * sin(radians(t)), z, 0, 0, t if face else 0])
    return out


class Pen:
    """Collects shapes. Heights grow from the placement: a box at z=2 stands on z=2."""

    def __init__(self) -> None:
        self.shapes: list[dict] = []

    def _add(self, k: str, m: str | None, at: Point | Sequence[Point], **kw) -> Pen:
        places = [list(p) for p in at] if at and not isinstance(at[0], int | float) else [list(at)]  # type: ignore[arg-type, index]
        s = {"k": k} | ({"m": m} if m else {}) | {a: v for a, v in kw.items() if v}
        if places != [[0, 0, 0]]:
            s["at"] = [[round(float(v), 3) for v in p] for p in places]
        self.shapes.append(s)
        return self

    def ext(self, o: Path, t: float, m: str, at: Point | Sequence[Point] = (0, 0, 0), holes: Iterable[Path] = (), b: float = 0) -> Pen:
        return self._add("ext", m, at, o=_flat(o), h=[_flat(h) for h in holes], t=round(t, 3), b=round(b, 3))

    def box(self, w: float, h: float, t: float, m: str, at: Point | Sequence[Point] = (0, 0, 0), r: float = 0, b: float = 0) -> Pen:
        return self.ext(rect(w, h, r), t, m, at, b=b)

    def cyl(self, d: float, t: float, m: str, at: Point | Sequence[Point] = (0, 0, 0), b: float = 0, hole: float = 0) -> Pen:
        return self.ext(circle(d), t, m, at, [circle(hole)] if hole else [], b)

    def rev(self, p: Sequence[Point], m: str, at: Point | Sequence[Point] = (0, 0, 0)) -> Pen:
        return self._add("rev", m, at, p=[[round(max(0, x), 3), round(y, 3)] for x, y in p])

    def loft(self, r: Sequence[Sequence[Point]], m: str, at: Point | Sequence[Point] = (0, 0, 0)) -> Pen:
        return self._add("loft", m, at, r=[[[round(float(v), 3) for v in p] for p in one] for one in r])

    def tube(self, p: Sequence[Point], d: float, m: str, at: Point | Sequence[Point] = (0, 0, 0), sharp: bool = False) -> Pen:
        return self._add("tube", m, at, p=[[round(float(v), 3) for v in q] for q in p], d=d, sharp=sharp)

    def text(self, s: str, z: float, m: str, at: Point | Sequence[Point] = (0, 0, 0), wrap: float = 0) -> Pen:
        return self._add("text", m, at, s=s, z=round(z, 3), wrap=round(wrap, 2))

    def mesh(self, n: str, m: str, at: Point | Sequence[Point] = (0, 0, 0), size: float = 0) -> Pen:
        return self._add("mesh", m, at, n=n, size=size)

    def put(self, other: Pen, at: Point | Sequence[Point] = (0, 0, 0)) -> Pen:
        return self._add("set", None, at, s=other.shapes)


def _flat(o: Path) -> Path:
    return {"c": [round(v, 3) for v in o["c"]]} if isinstance(o, dict) else [[round(p[0], 3), round(p[1], 3)] for p in o]


def turned(x: float, y: float, deg: float) -> tuple[float, float]:
    c, s = cos(radians(deg)), sin(radians(deg))
    return x * c - y * s, x * s + y * c


Matrix = list[list[float]]


def rpy(r: float, p: float, y: float) -> Matrix:
    """Roll, pitch and yaw in degrees about fixed axes, as robot description files give them."""
    (cr, sr), (cp, sp), (cy, sy) = ((cos(radians(v)), sin(radians(v))) for v in (r, p, y))
    return [[cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr], [sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr], [-sp, cp * sr, cp * cr]]


def mul(a: Matrix, b: Matrix) -> Matrix:
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def on(a: Matrix, v: tuple) -> list[float]:
    return [sum(a[i][k] * v[k] for k in range(3)) for i in range(3)]


def euler(m: Matrix) -> list[float]:
    """Back to the angles a placement uses: about x, then the new y, then the new z."""
    y = asin(max(-1.0, min(1.0, m[0][2])))
    if abs(m[0][2]) < 0.99999:
        return [degrees(atan2(-m[1][2], m[2][2])), degrees(y), degrees(atan2(-m[0][1], m[0][0]))]
    return [degrees(atan2(m[2][1], m[1][1])), degrees(y), 0.0]


def used(shapes: Iterable[dict]) -> set[str]:
    out: set[str] = set()
    for s in shapes:
        out |= used(s["s"]) if s["k"] == "set" else {s["m"]}
    return out
