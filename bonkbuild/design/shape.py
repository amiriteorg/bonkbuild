"""Printed parts as real solids: a canopy that snaps over the drone's gear board, and a lidar bracket for the Romi.

Sizes come from the board, the makers' drawings and the walls below. Design direction picks between edge treatments, vent
patterns, colours and a mark. It never sets a hole, a gap or a wall, and every part is checked after it is drawn.

Units mm. A canopy is drawn in its board's own frame: x right and y up as seen from above, z = 0 on top of the board.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import cos, hypot, radians, sin, sqrt, tan
from pathlib import Path

from ..schemas import Part, Solid
from ..vehicles.rover import ROMI_COVER_HOLES, ROMI_COVER_X, ROMI_COVER_Z
from .board import Board, Comp, _polygon
from .direction import Direction

WALL, ROOF, GAP = 1.2, 1.2, 0.25  # three lines of a 0.4 mm nozzle; the gap a home printer needs for parts that slide together
DENSITY = {"PETG": 1.27e-3, "PLA": 1.24e-3}  # g/mm3
MAX_STRAIN = {"PETG": 0.02, "PLA": 0.015}  # for a clip bent now and then; half of what the filament takes once
LIP, LIP_W = 0.5, 14.0  # how far a clip reaches under the board, and how wide it is
STACK_GAP = 2.5  # flight controller to gear board: room for its plugs and solder
MARK_DEEP = 0.6
SCREW = {2.0: 1.7, 2.5: 2.1}  # pilot hole for a screw that cuts its own thread in plastic


@dataclass
class Printed:
    id: str
    label: str
    solid: object  # build123d Part
    material: str
    color: str
    at: tuple[float, float, float]  # where the drawing's origin sits on the machine
    yaw_deg: float
    inlay: object | None = None  # the mark, as a second body in the accent colour
    accent: str = ""
    upright: bool = False  # prints standing as it is used; the others print on their roof
    checks: list[tuple[str, bool, str]] = field(default_factory=list)  # what was checked, did it pass, the numbers
    notes: list[str] = field(default_factory=list)

    @property
    def mass_g(self) -> float:
        return (self.solid.volume + (self.inlay.volume if self.inlay else 0)) * DENSITY[self.material]  # type: ignore[attr-defined]

    def box(self) -> Solid:
        """The simple stand-in the fit and balance checks use."""
        b = self.solid.bounding_box()  # type: ignore[attr-defined]
        c = ((b.min.X + b.max.X) / 2, (b.min.Y + b.max.Y) / 2, (b.min.Z + b.max.Z) / 2)
        x, y = turn(c[0], c[1], self.yaw_deg)
        return Solid(part_id=self.id, label=self.label, shape="box", size=(b.size.X, b.size.Y, b.size.Z), yaw_deg=self.yaw_deg,
                     pos=(self.at[0] + x, self.at[1] + y, self.at[2] + c[2]), mass_g=self.mass_g, collides=False)  # fmt: skip


def turn(x: float, y: float, deg: float) -> tuple[float, float]:
    c, s = cos(radians(deg)), sin(radians(deg))
    return x * c - y * s, x * s + y * c


def _shell(w: float, h: float, z0: float, form: str, inset: float):
    """The outside of the canopy, or with an inset its inside, so the wall stays as thick over the edges as on the sides."""
    from build123d import Axis, Polygon, Pos, RectangleRounded, chamfer, extrude, fillet

    w, top = w - 2 * inset, h - inset
    lean = inset * tan(radians(22.5))  # a 45 degree edge moves this much when the wall is taken off both faces
    if form == "faceted":
        r, cut = 5 + GAP + WALL - inset, 5.0 - lean
        s, a = 0.586 * r, w / 2
        plan = Polygon(*[(a, a - s), (a - s, a), (-a + s, a), (-a, a - s), (-a, -a + s), (-a + s, -a), (a - s, -a), (a, -a + s)], align=None)
    else:
        cut = (4.0 if form == "soft" else 1.2) - lean
        plan = RectangleRounded(w, w, 5 + GAP + WALL - inset)
    body = Pos(0, 0, z0) * extrude(plan, top - z0)
    body = chamfer(body.faces().sort_by(Axis.Z)[-1].edges(), max(cut, 0.4))
    if form == "soft" and not inset:
        rim = [e for e in body.edges() if e.center().Z > top - cut - 0.01 and _level(e)]
        body = fillet(rim, 2.2)
    return body


def _level(e) -> bool:
    b = e.bounding_box()
    return b.max.Z - b.min.Z < 1e-3


def _vents(style: str, half: float, keep: float) -> list[tuple[float, float, str]]:
    """Centres of the openings that fit a square field, leaving out a square in the middle for the mark."""
    if style == "none":
        return []
    px, py, rx, ry = {"slots": (3.6, 11.0, 0.8, 4.5), "hex": (5.2, 4.503, 2.1, 2.1), "round": (4.8, 4.8, 1.6, 1.6)}[style]
    nx, ny = int((half - rx) / px + 0.5) + 1, int((half - ry) / py + 0.5) + 1
    out = []
    even = style == "slots" and int((half * 2) / py) % 2 == 0
    for j in range(-ny, ny + 1):
        for i in range(-nx, nx + 1):
            x = (i + 0.5 * (style == "hex" and j % 2)) * px
            y = (j + 0.5 * even) * py
            if abs(x) + rx <= half and abs(y) + ry <= half and (abs(x) - rx >= keep or abs(y) - ry >= keep or not keep):
                out.append((x, y, style))
    return out


def _openings(where: list[tuple[float, float, str]], z0: float, z1: float):
    from build123d import Circle, Pos, RegularPolygon, Rot, Sketch, SlotOverall, extrude

    shape = {"slots": lambda: Rot(0, 0, 90) * SlotOverall(9, 1.6), "hex": lambda: RegularPolygon(2.1, 6, rotation=30), "round": lambda: Circle(1.6)}
    if not where:
        return None
    return Pos(0, 0, z0) * extrude(Sketch() + [Pos(x, y) * shape[s]() for x, y, s in where], z1 - z0)


def _mark(d: Direction, size: float, z0: float, depth: float):
    """The logo as a body: outer outlines filled, holes left out."""
    from build123d import Polygon, Pos, Sketch, extrude

    def area(p) -> float:
        return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(p, p[1:] + p[:1], strict=True)) / 2

    if not d.mark:
        return None
    loops = sorted(d.mark, key=lambda p: -abs(area(p)))
    out = area(loops[0]) > 0
    s = Sketch()
    for p in loops:
        face = Polygon(*[(x * size, y * size) for x, y in p], align=None)
        s = s + face if (area(p) > 0) == out else s - face
    return Pos(0, 0, z0) * extrude(s, depth, dir=(0, 0, 1))  # a traced outline can face down, and then so would the body


def keepouts(b: Board, extra: list[tuple[str, tuple, tuple]] = ()) -> list[tuple[str, tuple[float, float, float], tuple[float, float, float]]]:
    """What the canopy may not touch: (name, middle, size) boxes for everything on the board, with cables plugged in."""
    out = [("board", (0, 0, -b.thickness / 2), (*_extent(b), b.thickness))]
    for c in b.comps:
        x, y = c.turn(*c.body_at)
        l, w = c.size(c.body[0], c.body[1])  # noqa: E741
        high = c.z + c.body[2]
        out.append((c.ref, (x, -y, high / 2), (l, w, high)))
        if "SH_" in c.footprint:  # its plug, and the first bend of the cable
            ox, oy = c.turn(0, 5.5)
            out.append((f"plug in {c.ref}", (ox, -oy, 1.5), (*c.size(len(c.pads) - 2 + 1.5, 6.5), 3.0)))
        if c.part and c.part.category == "radio":
            edge = max(abs(p[1]) for p in b.outline)
            out.append(("USB plug", (x, -(edge + 4), 2.6), (12.0, 10.0, 6.5)))
    r = b.head_mm / 2
    out += [(f"screw {i + 1}", (x, -y, 1.2), (2 * r * 0.9, 2 * r * 0.9, 2.4)) for i, (x, y, _) in enumerate(b.holes)]
    return out + list(extra)


def _extent(b: Board) -> tuple[float, float]:
    xs, ys = [p[0] for p in b.outline], [p[1] for p in b.outline]
    return max(xs) - min(xs), max(ys) - min(ys)


def riding(b: Board, rx: Part | None) -> list[tuple[str, tuple, tuple]]:
    """What is taped above the board: a compass too big to fit between the screws, and the receiver, which has no holes.
    It goes on top of the compass, the one flat spot with nothing hot below."""
    out = [(p.category, mid, (p.dimensions_mm.l, p.dimensions_mm.w, p.dimensions_mm.h)) for p, mid in b.taped if p.dimensions_mm]
    comp = next((c for c in b.comps if c.part and c.part.category == "compass"), None)
    spot = (comp.x, -comp.y, comp.z + comp.body[2]) if comp else (*out[0][1][:2], out[0][1][2] + out[0][2][2] / 2) if out else None
    if rx and rx.dimensions_mm and spot:
        d = rx.dimensions_mm
        out.append(("receiver", (spot[0], spot[1], spot[2] + 0.5 + d.h / 2), (d.l, d.w, d.h)))
    return out


def antenna_gap(keep: list) -> tuple[float, float] | None:
    """Between the two cable plugs at the front: where it is, and how high they are."""
    plugs = sorted((x, w, z + h / 2) for n, (x, y, z), (w, _, h) in keep if n.startswith("plug") and y > 0)
    if len(plugs) != 2:
        return None
    (x0, w0, t0), (x1, w1, t1) = plugs
    return (x0 + w0 / 2 + x1 - w1 / 2) / 2, min(t0, t1)


def canopy(b: Board, d: Direction, fc_top: float, rx: Part | None = None, material: str = "PETG") -> Printed:
    from build123d import Align, Box, Pos

    side = _extent(b)[0]
    taped = riding(b, rx)
    keep = keepouts(b, taped)
    slope = side / 2 + GAP - {"soft": 4.0, "crisp": 1.2, "faceted": 5.0}[d.form]  # from here outwards the roof comes down at 45 degrees
    inner_h = max(m[2] + s[2] / 2 + max(1.0, 0.4 + max(abs(m[0]) + s[0] / 2, abs(m[1]) + s[1] / 2) - slope)
                  for n, m, s in keep if not n.startswith(("board", "screw", "plug", "USB")))  # fmt: skip
    w, h, z0 = side + 2 * (GAP + WALL), inner_h + ROOF, -b.thickness - 1.6
    body = _shell(w, h, z0, d.form, 0) - _shell(w, h, z0 - 1, d.form, WALL)
    low = (Align.CENTER, Align.CENTER, Align.MIN)
    a = w / 2

    # Two clips on the left and right edges: slits free a strip of wall, a wedge under the board holds it.
    free = inner_h - 1.5
    for s in (-1, 1):
        for y in (-1, 1):
            body -= Pos(s * a, y * (LIP_W / 2 + 0.4), z0 - 1) * Box(4 * WALL, 0.8, free - z0 + 1, align=low)
        body += _wedge(s, side / 2 + GAP, -b.thickness - 0.15, z0)
        for y in (-1, 1):  # what the board's top face rests against
            body += Pos(s * (side / 2 + GAP - 0.4), y * 11.0, 0.1) * Box(1.7, 1.6, inner_h, align=low)
    body = body & _shell(w, h, z0, d.form, 0)  # nothing sticks out of the skin

    # Doors for the cables and for USB, open at the bottom so the canopy lifts off with everything plugged in.
    for name, (x, y, z), (l, _, hh) in keep:  # noqa: E741
        if name.startswith(("plug", "USB")):
            out = 1 if y > 0 else -1
            body -= Pos(x, out * a, z0 - 1) * Box(l + 1.0, 5 * WALL + 2, z + hh / 2 + 0.5 - z0 + 1, align=low)

    if rx and (gap := antenna_gap(keep)):  # one opening instead of two, so the receiver's antenna has a way out
        x, top = gap
        body -= Pos(x, a, z0 - 1) * Box(4.0, 5 * WALL + 2, top + 0.5 - z0 + 1, align=low)

    flat = a - {"soft": 4.6, "crisp": 1.2, "faceted": 5.0}[d.form] - 1.2
    mark = 13.0 if d.mark else 0.0
    if (cut := _openings(_vents(d.vents, flat, mark / 2 + 1.2 if mark else 0), inner_h - 1, h + 1)) is not None:
        body -= cut
    logo = _mark(d, mark, h - MARK_DEEP, MARK_DEEP)
    if logo is not None:
        body -= logo
    x = Printed("canopy", "Canopy", body, material, d.body, (0, 0, fc_top + STACK_GAP + b.thickness), -45, logo, d.accent)
    reach = free - (-b.thickness)
    strain = 1.5 * WALL * LIP / reach**2
    x.checks += [
        _whole(body),
        _apart(body, keep[1:], [("board", _slab(b))]),
        ("clips", strain <= MAX_STRAIN[material],
         f"Clips bend {LIP:g} mm over {reach:.1f} mm: {strain:.1%} strain, {MAX_STRAIN[material]:.1%} allowed for {material}."),
        _printable(body if logo is None else body + logo),
    ]
    two = "The mark is its own body for a second colour. In one colour, leave that body out: the recess then bridges and looks rougher."
    x.notes = [f"Print upside down in {material}: 0.2 mm layers, 3 walls, no supports.", *([two] if logo else []),
               "The radio's antenna sticker goes inside the roof, away from the screws."
               + (" The receiver's antenna leaves between the two cable plugs. Tape it to the wall outside, "
                  "pointing up and away from the props." if rx else "")]  # fmt: skip
    return x


def _slab(b: Board):
    from build123d import Polygon, Pos, extrude

    turned = [(x, -y) for x, y in reversed(_polygon(b))]  # reversed, or the mirrored outline would face down and grow the wrong way
    return Pos(0, 0, -b.thickness) * extrude(Polygon(*turned, align=None), b.thickness)


def _wedge(s: int, face: float, top: float, bottom: float):
    """A clip lip: flat on top, sloped below so it rides over the board edge."""
    from build123d import Plane, Polygon, extrude

    tip = face - GAP - LIP
    p = [(s * (face + 0.3), top), (s * tip, top), (s * tip, top - 0.35), (s * (face - 0.05), bottom), (s * (face + 0.3), bottom)]
    return extrude(Plane.XZ * Polygon(*p, align=None), LIP_W / 2, both=True)


def bracket(lidar: Part, d: Direction, material: str = "PETG") -> Printed:
    """Four posts and a plate over the Romi's battery cover. Drawn in chassis axes: x to the right, y forward, z = 0 on the cover."""
    from build123d import Align, Axis, Circle, Cylinder, Pos, RegularPolygon, Sketch, chamfer, extrude, fillet, make_hull

    assert lidar.holes and lidar.dimensions_mm
    y0, tall, plate = ROMI_COVER_X, 15.0, 3.0
    low = (Align.CENTER, Align.CENTER, Align.MIN)
    pads = [(sx * x, y, 4.5) for sx in (-1, 1) for x, y in ROMI_COVER_HOLES]
    pads += [(x, y + y0, 5.0) for x, y in lidar.holes.at]
    hull = make_hull((Sketch() + [Pos(x, y) * Circle(r) for x, y, r in pads]).edges())
    top = Pos(0, 0, tall - plate) * extrude(hull, plate)
    rim = top.faces().sort_by(Axis.Z)[-1].edges()
    top = {"soft": lambda: fillet(rim, 1.4), "crisp": lambda: chamfer(rim, 0.6), "faceted": lambda: chamfer(rim, 1.4)}[d.form]()
    body = top
    for x, y, r in pads[:4]:
        foot = Circle(r - 0.5) if d.form == "soft" else RegularPolygon(r - 0.3, 8, rotation=22.5)
        body += Pos(x, y, 0) * extrude(foot, tall - plate + 0.5)
        body -= Pos(x, y, -1) * Cylinder(SCREW[2.0] / 2, 9.0, align=low)
    for x, y, _ in pads[4:]:
        body -= Pos(x, y, tall - plate - 1) * Cylinder((lidar.holes.d_mm + 0.4) / 2, plate + 2, align=low)
    field_ = [(x, y + y0, s) for x, y, s in _vents(d.vents if d.vents != "none" else "round", 15.5, 0)]
    if (cut := _openings(field_, tall - plate - 1, tall + 1)) is not None:
        body -= cut
    out = Printed("lidar_bracket", "Lidar bracket", body, material, d.body, (0, 0, ROMI_COVER_Z), -90)
    grip = 6.0 - plate
    parts = [("lidar", (0, y0, tall + 20.65), (55.6, 55.6, 41.3)), ("battery cover", (0, -13.5, -1), (150, 67, 2))]
    parts += [("carrier board", (0, 45.75, 7.5), (112, 44.5, 15))]
    parts += [("wheel", (s * 70.5, 0, 0), (15, 70, 70)) for s in (-1, 1)] + [("motor", (s * 50, 2, 9), (36, 28, 40)) for s in (-1, 1)]
    beam, wheel = ROMI_COVER_Z + tall + C1_BEAM, 70.0
    out.checks += [
        _whole(body),
        _apart(body, parts),
        ("lidar screws", grip <= (lidar.holes.max_depth_mm or 99),
         f"M2.5 x 6 screws reach {grip:g} mm into the lidar. {lidar.holes.max_depth_mm:g} mm is the most it takes."),
        ("view", beam > wheel + 3, f"The beam passes {beam - wheel:.0f} mm above the wheels."),
        _printable(body),
    ]
    out.notes = [f"Print it standing on its plate, posts up, in {material}: 0.2 mm layers, 3 walls, no supports.",
                 "Screw the lidar on first, from below, with four M2.5 x 6. Then four M2 x 8 go up from the empty battery bay into the posts."]  # fmt: skip
    return out


C1_BEAM = 29.8  # mm above the lidar's base, from Slamtec's drawing


# ------------------------------------------------------------------------------ checks


def _whole(body) -> tuple[str, bool, str]:
    n, hollows = len(body.solids()), len(body.shells()) - len(body.solids())
    text = f"One closed solid, {body.volume / 1000:.1f} cm³." if n == 1 else f"The drawing fell into {n} pieces."
    if hollows:
        text = "There is a hollow inside that nobody can see or reach."
    return ("solid", bool(body.is_valid) and n == 1 and not hollows, text)


def _apart(body, others: list, drawn: list = ()) -> tuple[str, bool, str]:
    """Real overlap of the printed solid with everything around it."""
    from build123d import Box, Pos

    bad = []
    for name, thing in [(name, Pos(*mid) * Box(*size)) for name, mid, size in others] + list(drawn):
        both = body & thing
        v = sum(s.volume for s in both.solids()) if both is not None else 0
        if v > 0.01:
            bad.append(f"{name} ({v:.1f} mm3)")
    return ("clear", not bad, "Cuts into " + ", ".join(bad) + "." if bad else f"No overlap with the {len(others) + len(drawn)} things around it.")


def mesh(shape, tolerance: float = 0.06) -> tuple[list, list]:
    pts, tris = shape.tessellate(tolerance, 0.3)
    return [(p.X, p.Y, p.Z) for p in pts], tris


def _printable(body, upright: bool = False) -> tuple[str, bool, str]:
    """Faces over thin air are steeper than 50 degrees and not on the bed. A few short bridges are fine."""
    pts, tris = mesh(body)
    if upright:  # look at it from below instead
        pts = [(x, -y, -z) for x, y, z in pts]
    bed, air = max(p[2] for p in pts), 0.0
    for a, b, c in tris:
        p, q, r = pts[a], pts[b], pts[c]
        u, v = [q[k] - p[k] for k in range(3)], [r[k] - p[k] for k in range(3)]
        n = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
        size = sqrt(sum(k * k for k in n))
        if size and n[2] / size > sin(radians(50)) and max(p[2], q[2], r[2]) < bed - 0.3:
            air += size / 2
    return ("overhang", air <= 60, f"{air:.0f} mm² hangs free when printed {'upright' if upright else 'upside down'}. Up to 60 mm² is fine.")


# ------------------------------------------------------------------------------- files


def export(p: Printed, folder: Path) -> list[Path]:
    """STEP for CAD, STL for any slicer, 3MF with the mark as its own coloured body."""
    from build123d import Color, Compound, Mesher, Rot, export_step, export_stl

    folder.mkdir(parents=True, exist_ok=True)
    out = [folder / f"{p.id}.{k}" for k in ("step", "stl", "3mf")]
    lay = Rot(0, 0, 0) if p.upright else Rot(180, 0, 0)  # covers and brackets print on their roof
    bodies = []
    for shape, color, name in ((p.solid, p.color, p.label), (p.inlay, p.accent, "Mark")):
        if shape is not None:
            for s in shape.solids():
                s.label, s.color = name, Color(color)
                bodies.append(s)
    export_step(Compound(label=p.label, children=bodies), str(out[0]))
    export_stl(lay * p.solid, str(out[1]), tolerance=0.02, angular_tolerance=0.1)
    m = Mesher()
    for s in bodies:
        t = lay * s
        t.label, t.color = s.label, s.color
        m.add_shape(t, linear_deflection=0.02, angular_deflection=0.1)
    m.write(str(out[2]))
    return out


def comp_solid(c: Comp, at: tuple[float, float, float], yaw: float, top: float) -> Solid:
    """A module on a board, placed on the machine. `at` is the board's middle, `top` its upper face."""
    assert c.part
    bx, by = c.turn(*c.body_at)
    x, y = turn(bx, -by, yaw)
    l, w = c.size(c.body[0], c.body[1])  # noqa: E741
    return Solid(part_id=c.part.id, label=c.part.name, shape="box", size=(l, w, c.body[2]), yaw_deg=yaw,
                 pos=(at[0] + x, at[1] + y, top + c.z + c.body[2] / 2), mass_g=c.part.mass_g or 0)  # fmt: skip


def farthest(b: Board) -> float:
    return max(hypot(x, y) for x, y in b.outline)
