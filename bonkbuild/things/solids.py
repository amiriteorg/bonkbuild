"""A drawn thing as a STEP assembly: round is round, not cut into flat pieces, so a workshop can measure it and a CAD program can change it.

Drawn once more with build123d, from the same shapes and sums. What no such program knows by itself, a hull of any kind, a loft or a twist, comes
with flat faces, from the same mesh as the STL. Each piece is then compared with its mesh. Where the two differ, the mesh goes in.
"""

from __future__ import annotations

import tempfile
from collections.abc import Iterable
from math import acos, hypot, sin, tan
from pathlib import Path
from typing import Any

from ..looks.kit import euler, rgb, rpy
from . import kernel, ready
from .draw import HOLES, Draw, Made, gear
from .kernel import Poly, Tri
from .model import Piece, Shape, Wish

MANY = 6000  # triangles. More than that would take minutes and make a file nobody opens
OFF = 0.02  # how much a piece may differ in volume from its mesh, whose circles have corners
Body = list  # of build123d solids


def there() -> bool:
    from importlib.util import find_spec

    return find_spec("build123d") is not None


def _solids(x: Any) -> Body:
    if x is None:
        return []
    if isinstance(x, Iterable) and not hasattr(x, "solids"):
        return [s for y in x for s in _solids(y)]
    return list(x.solids())


def _outline(points: Poly, r: float) -> Any:
    """A face with its corners cut to real arcs, as large as `soft` in draw.py makes them."""
    from build123d import Edge, Face, Wire

    points = [p for i, p in enumerate(points) if hypot(p[0] - points[i - 1][0], p[1] - points[i - 1][1]) > 1e-6]
    ends: list[tuple] = []  # of each corner: where it starts, its middle, where it stops
    for i, (x, y) in enumerate(points):
        (ax, ay), (bx, by) = points[i - 1], points[(i + 1) % len(points)]
        lu, lv = hypot(ax - x, ay - y), hypot(bx - x, by - y)
        ux, uy, vx, vy = (ax - x) / lu, (ay - y) / lu, (bx - x) / lv, (by - y) / lv
        half = acos(max(-1.0, min(1.0, ux * vx + uy * vy))) / 2
        if r <= 0 or half > 1.54 or half < 0.03:
            ends.append(((x, y), None, (x, y)))
            continue
        back = min(r / tan(half), lu / 2.01, lv / 2.01)
        q, long = back * tan(half), hypot(ux + vx, uy + vy)
        k = (q / sin(half) - q) / long
        ends.append(((x + ux * back, y + uy * back), (x + (ux + vx) * k, y + (uy + vy) * k), (x + vx * back, y + vy * back)))
    edges = []
    for i, (a, mid, b) in enumerate(ends):
        if mid:
            edges.append(Edge.make_three_point_arc((*a, 0), (*mid, 0), (*b, 0)))
        c = ends[(i + 1) % len(ends)][0]
        if hypot(c[0] - b[0], c[1] - b[1]) > 1e-6:
            edges.append(Edge.make_line((*b, 0), (*c, 0)))
    return Face(Wire(edges))


def _volume(s: Any) -> float:
    """Of its surface cut into triangles. The CAD kernel's own figure is off by 3 % for a cone with grooves."""
    v, t = s.tessellate(0.05)
    return kernel.volume(([(q.X, q.Y, q.Z) for q in v], t))[0]


def _flat(t: Tri) -> Body:
    """A solid with the faces of a mesh. Triangles that lie in one plane become one face."""
    from build123d import Face, Shell, Solid, Wire

    if len(t[1]) > MANY:
        raise ValueError(f"{len(t[1])} triangles are too many")
    faces = []
    for f in t[1]:
        p = [t[0][i] for i in f]
        if kernel.hypot3(kernel.normal(t, f)) > 1e-7:
            faces.append(Face(Wire.make_polygon(p, close=True)))
    return _solids(Solid(Shell(faces)).clean())


class _Kernel:
    """The calls of kernel.py that putting shapes together needs."""

    single = False  # one tool after the other. Slower, and right in some cases where all at once isn't

    def join(self, xs: list[Body]) -> Body:
        each = _solids(xs)
        if self.single:
            out: Body = []
            for s in each:
                out = _solids(out[0].fuse(*out[1:], s)) if out else [s]
            return out
        return each if len(each) < 2 else _solids(each[0].fuse(*each[1:]))

    def cut(self, a: Body, xs: list[Body]) -> Body:
        by = _solids(xs)
        if self.single:
            for x in by:
                a = [s for one in a for s in _solids(one.cut(x))]
            return a
        return [s for one in a for s in _solids(one.cut(*by))]

    def both(self, a: Body, b: Body) -> Body:
        return self.join([_solids(x.intersect(y)) for x in a for y in b])

    def put(self, a: Body, turn: tuple, at: tuple) -> Body:
        from build123d import Location

        where = Location(tuple(at), tuple(euler(rpy(*turn))))
        return [where * s for s in a]

    def flip(self, a: Body, axis: str) -> Body:
        from build123d import Plane

        return _solids([s.mirror(Plane.YZ if axis == "x" else Plane.XZ) for s in a])

    def empty(self, a: Body) -> bool:
        return not a

    def bounds(self, a: Body) -> tuple[float, ...]:
        b = [s.bounding_box() for s in a]
        return (*(min(getattr(q.min, i) for q in b) for i in "XYZ"), *(max(getattr(q.max, i) for q in b) for i in "XYZ"))

    def tris(self, a: Body) -> Tri:
        return [], []


class Exact(Draw):
    def __init__(self, native: Draw) -> None:
        self.thing, self.known, self.k, self.native = native.thing, native.known, _Kernel(), native
        self.corners = False  # something in the piece had to come from the mesh

    def one(self, s: Shape) -> Body:
        from build123d import Axis, Face, Plane, Solid, Wire

        _ = self._
        up = lambda face, h: _solids(Solid.extrude(face, (0, 0, h)))  # noqa: E731
        if s.kind == "box" and s.size:
            x, y, z = (_(v) for v in s.size)
            r = min(_(s.round or 0), x / 2 - 0.01, y / 2 - 0.01)
            return up(_outline([(-x / 2, -y / 2), (x / 2, -y / 2), (x / 2, y / 2), (-x / 2, y / 2)], r if r >= 0.05 else 0), z)
        if s.kind == "cylinder":
            a, h = _(s.d), _(s.h)
            b = a if s.d2 is None else _(s.d2)
            return [Solid.make_cylinder(a / 2, h) if abs(a - b) < 1e-6 else Solid.make_cone(a / 2, b / 2, h)]
        if s.kind == "ball":
            return [Solid.make_sphere(_(s.d) / 2, angle1=-90, angle2=90, angle3=360)]
        if s.kind == "outline" and s.points and not _(s.twist or 0) and _(1 if s.top is None else s.top) == 1:
            pts = [(_(x), _(y)) for x, y in s.points]
            return up(_outline(pts, _(s.round or 0)), _(s.h))
        if s.kind == "spin" and s.points:
            ring = Wire.make_polygon([(max(0.0, _(x)), 0, _(z)) for x, z in s.points], close=True)
            return _solids(Solid.revolve(Face(ring), 360, Axis.Z))
        if s.kind == "gear" and not _(s.twist or 0):
            return up(Face(Wire.make_polygon([(x, y, 0) for x, y in gear(round(_(s.teeth)), _(s.module))], close=True)), _(s.h))
        if s.kind == "screw" and s.screw:
            (d, head), h = HOLES[s.screw], _(s.h)
            sink = min((head - d) / 2, h * 0.8)
            at = lambda z: Plane((0, 0, z))  # noqa: E731
            return self.k.join([[Solid.make_cylinder(d / 2, h + 2, at(-1))], [Solid.make_cone(head / 2 - sink, head / 2, sink, at(h - sink))],
                                [Solid.make_cylinder(head / 2, 40, at(h - 0.01))]])  # fmt: skip
        self.corners = True
        return _flat(self.native.k.tris(self.native.one(s)))

    def checked(self, p: Piece, m: Made) -> tuple[Body, bool]:
        """The piece, and whether every curve in it is a real one."""
        want, b0 = kernel.volume(m.mesh)[0], [f(v[i] for v in m.mesh[0]) for f in (min, max) for i in range(3)]
        for self.k.single in (False, True):
            self.corners = False
            try:
                a = _solids([s.clean() for s in self.piece(p).solid])
                b = self.k.bounds(a)
            except Exception:  # noqa: BLE001, S112  what a CAD kernel throws has no common name
                continue
            if all(s.is_valid for s in a) and abs(sum(map(_volume, a)) - want) <= OFF * want and all(abs(x - y) < 0.3 for x, y in zip(b, b0, strict=True)):
                return a, not self.corners
        return _flat(m.mesh), False


def step(wish: Wish) -> tuple[str, list[str], list[str]]:
    """The file, which pieces have flat faces where they should be curved, and which had too many of those to go in."""
    if not there():
        raise ValueError("A STEP file needs build123d: pip install 'bonkbuild[design]'")
    from build123d import Color, Compound, Location, export_step

    from .build import paint
    from .judge import work

    d = Draw(ready.thing_of(wish), wish.own)
    try:
        exact, flat, out, children = Exact(d), [], [], []
        for m in work(wish).made:  # there, what isn't part of the thing itself stands beside it
            p = m.piece
            try:
                body, real = exact.checked(p, m)
            except Exception:  # noqa: BLE001
                out.append(p.label)
                continue
            if not real:
                flat.append(p.label)
            for i, (_, at) in enumerate(m.placed):
                one = Compound([Location(at[:3], tuple(euler(rpy(*at[3:])))) * s for s in body])
                one.label, one.color = p.label + (f" {i + 1}" if len(m.placed) > 1 else ""), Color(*(v / 255 for v in rgb(paint(p))))
                children.append(one)
        if not children:
            raise ValueError("It is too finely shaped for a STEP file. Take the STL files.")
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "thing.step"
            export_step(Compound(label=d.thing.name, children=children), str(f), write_pcurves=False)
            return f.read_text(encoding="utf-8"), flat, out
    finally:
        d.k.done()


