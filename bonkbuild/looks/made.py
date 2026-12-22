"""What Bonkbuild draws itself: the circuit board straight from its layout, and the printed parts from their CAD solids."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import atan2, degrees, hypot
from typing import TYPE_CHECKING

from ..schemas import Part
from . import elec as e
from .kit import Pen, circle, rect, rounded

if TYPE_CHECKING:  # the design stage needs packages the browser engine doesn't have
    from ..design.board import Board, Comp


@dataclass
class Made:
    """Parts from the design stage, for scene()."""

    board: Board | None = None
    at: tuple[float, float, float] = (0, 0, 0)  # the board's middle, on its top face
    yaw: float = 0
    prints: dict[str, tuple[str, list[tuple[Pen, str]]]] = field(default_factory=dict)  # id -> label, bodies. Already in place


COPPER = {
    "black": "#26282D",
    "green": "#1B7040",
    "blue": "#24559F",
    "white": "#DEDED8",
    "red": "#BC2A30",
    "yellow": "#EFC631",
    "purple": "#5D2B7E",
}  # tracks show through the mask


def triangles(points: list, faces: list, m: str) -> Pen:
    p = Pen()
    p.shapes.append({"k": "tri", "m": m, "v": [round(float(v), 2) for q in points for v in q], "f": [int(i) for t in faces for i in t]})
    return p


def _track(p: Pen, w: float, x0: float, y0: float, x1: float, y1: float, m: str, z: float) -> None:
    long = hypot(x1 - x0, y1 - y0)
    if long > 0.01:
        p.ext(rect(long + w, w, w * 0.49, steps=3), 0.02, m, ((x0 + x1) / 2, (y0 + y1) / 2, z, 0, 0, degrees(atan2(y1 - y0, x1 - x0))))


def board(b: Board) -> Pen:
    """Top face at z = 0. The layout counts y downwards, like KiCad. Here y goes up."""
    p, t, mask = Pen(), b.thickness, b.mask.lower()
    pads = b.pads()
    drills = [(x, -y, pad.drill, max(w, h)) for _, pad, x, y, w, h in pads if pad.drill]
    holes = [circle(d, x, -y) for x, y, d in b.holes] + [circle(d, x, y) for x, y, d, _ in drills]
    p.ext(rounded([[x, -y] for x, y in b.outline][::-1], b.corner), t, e.MASK[mask], (0, 0, -t), holes)
    for x, y, d in b.holes:
        p.ext(circle(b.head_mm, x, -y), t + 0.06, "gold", (0, 0, -t - 0.03), [circle(d, x, -y)])
    for x, y, d, w in drills:
        p.ext(circle(w), t + 0.08, "gold", (x, y, -t - 0.04), [circle(d)])
    flat = [(x, -y, w, h) for _, pad, x, y, w, h in pads if not pad.drill]
    for x, y, w, h in flat:
        p.box(w, h, 0.05, "tin", (x, y, 0), r=min(w, h) * 0.2)
    for _, layer, w, x0, y0, x1, y1 in b.tracks:
        _track(p, w, x0, -y0, x1, -y1, COPPER[mask], 0.0 if layer == 0 else -t - 0.02)
    if b.vias:
        p.ext(circle(0.7), t + 0.06, "gold", [[x, -y, -t - 0.03] for _, x, y in b.vias], [circle(0.3)])
    ink = "dark" if mask in ("white", "yellow") else "label"
    for c in b.comps:
        _comp(p, c, ink)
    for part, mid in b.taped:
        d = part.dimensions_mm
        if d:
            p.box(min(11.0, d.l * 0.55), d.w * 0.6, mid[2] - d.h / 2, "foam", (mid[0], mid[1], 0))
    return p


def _comp(p: Pen, c: Comp, ink: str) -> None:
    n = sum(1 for q in c.pads if q.name != "MP")
    at = (c.x, -c.y, 0, 0, 0, c.rot)
    name = c.footprint.removeprefix("bonkbuild:")
    if c.part:
        if c.z and c.part.pinout:  # sockets or pin rows under a raised module
            rows: dict[float, list[float]] = {}
            across = len({q.x for q in c.pads}) > len({q.y for q in c.pads})  # pins in lines along x
            for q in c.pads:
                rows.setdefault(q.y if across else q.x, []).append(q.x if across else q.y)
            for k, line in rows.items():
                mid, count = (min(line) + max(line)) / 2, len(line)
                row = e.socket(count, h=8.5) if c.z > 5 else Pen().box(count * 2.54, 2.4, c.z, "black", b=0.2)
                where = (mid, -k, 0) if across else (k, -mid, 0, 0, 0, 90)
                if c.z > 8.5:  # the module's own pin strip closes the gap
                    row.box(count * 2.54, 2.4, c.z - 8.5, "black", (0, 0, 8.5), b=0.2)
                p.put(Pen().put(row, where), at)
        elif c.part.pinout and c.part.pinout.drill_mm:
            for q in c.pads:
                p.put(Pen().cyl(0.7, 3.4, "gold", (q.x, -q.y, -2.0)), at)
        return
    if name.startswith("JST_SH"):
        p.put(Pen().put(e.sh(n), (0, -2.6, 0, 0, 0, 180)), at)
    elif name.startswith("JST_XH"):
        p.put(Pen().put(e.xh(n), (0, -0.53, 0)), at)
    elif name.startswith("Terminal"):
        p.put(e.screw_terminal(2, 5.08), at)
    elif name == "0805":
        p.put(e.resistor("0805") if "Ω" in c.value else e.small("0805"), at)
    elif name == "SMA":
        p.put(Pen().box(4.3, 2.6, 2.2, "chip", b=0.15).box(0.5, 2.6, 0.03, "label", (-1.4, 0, 2.2)).box(5.0, 1.5, 0.4, "tin"), at)
    elif name == "NANO2":
        p.put(Pen().box(6.1, 2.69, 2.69, "white", b=0.1).box(1.4, 2.8, 2.8, "tin", [[2.4, 0, 0], [-2.4, 0, 0]]).text("4 A", 1.2, "dark", (0, 0, 2.71)), at)
    if c.ref[0] in "JR" or c.ref.startswith("TP"):
        x, y = c.turn(0, c.body[1] / 2 + 1.0) if not name.startswith("JST_SH") else c.turn(0, -4.2)
        p.text(c.value.split()[0] if c.ref.startswith("TP") else c.ref, 1.1, ink, (x, -y, 0.03))


def module_at(c: Comp) -> tuple[tuple[float, float, float], float]:
    """Where a bought module's own drawing goes on the board, and how far it is turned."""
    return (c.x, -c.y, c.z), c.rot


def plug_at(c: Comp) -> tuple[tuple[float, float, float], tuple[float, float]]:
    """The mouth of a side-entry plug and the way it faces."""
    x, y = c.turn(0, 2.6)
    fx, fy = c.turn(0, 3.6)
    return (x, -y, 1.6), (fx - x, y - fy)


def raised(part: Part) -> float:
    return part.pinout.raised_mm if part.pinout else 0.0
