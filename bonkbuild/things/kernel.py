"""The geometry engine, Manifold. As a Python module here, as WebAssembly in the browser, behind the same few calls.

In the browser its objects live outside Python's memory. done() frees them, so every job ends with it.
"""

from __future__ import annotations

import sys
from math import ceil, cos, pi, sin
from typing import Any

Poly = list[tuple[float, float]]
Tri = tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]


def around(d: float) -> int:
    """Corners of a circle: enough that it looks and prints round, and a multiple of four so that it is as wide as it says."""
    return 4 * max(5, min(32, ceil(abs(d) ** 0.5 * 1.6)))


def circle(d: float, x: float = 0, y: float = 0) -> Poly:
    n = around(d)
    return [(x + d / 2 * cos(2 * pi * i / n), y + d / 2 * sin(2 * pi * i / n)) for i in range(n)]


class Native:
    def __init__(self) -> None:
        import manifold3d as m

        self.M, self.X, self.op = m.Manifold, m.CrossSection, m.OpType

    def pull(self, polys: list[Poly], h: float, twist: float = 0, top: float = 1) -> Any:
        return self.M.extrude(self.X(polys), h, max(1, ceil(abs(twist) / 4)) if twist else 0, twist, (top, top))

    def spin(self, poly: Poly, n: int) -> Any:
        return self.M.revolve(self.X([poly]), n)

    def join(self, xs: list) -> Any:
        return xs[0] if len(xs) == 1 else self.M.batch_boolean(xs, self.op.Add)

    def cut(self, a: Any, xs: list) -> Any:
        return self.M.batch_boolean([a, *xs], self.op.Subtract)

    def both(self, a: Any, b: Any) -> Any:
        return self.M.batch_boolean([a, b], self.op.Intersect)

    def hull(self, xs: list) -> Any:
        return self.M.batch_hull(xs)

    def put(self, a: Any, turn: tuple, at: tuple) -> Any:
        return a.rotate(tuple(turn)).translate(tuple(at)) if any(turn) else a.translate(tuple(at))

    def flip(self, a: Any, axis: str) -> Any:
        return a.mirror((1, 0, 0) if axis == "x" else (0, 1, 0))

    def slice(self, a: Any, z: float) -> Any:
        return a.slice(z)

    def shadow(self, a: Any) -> list[Poly]:
        return self.polys(a.project())

    def polys(self, s: Any) -> list[Poly]:
        return [[(float(x), float(y)) for x, y in p] for p in s.to_polygons()]

    def grown(self, s: Any, by: float) -> Any:
        return s.offset(by)

    def less(self, a: Any, b: Any) -> Any:
        return a - b

    def common(self, a: Any, b: Any) -> Any:
        return a ^ b

    def flat(self, polys: list[Poly]) -> Any:
        return self.X(polys)

    def tris(self, a: Any) -> Tri:
        m = a.to_mesh()
        return [tuple(map(float, v[:3])) for v in m.vert_properties.tolist()], [tuple(t) for t in m.tri_verts.tolist()]

    def bounds(self, a: Any) -> tuple[float, ...]:
        return tuple(a.bounding_box())

    def pieces(self, a: Any) -> int:
        return len(a.decompose())

    def gap(self, a: Any, b: Any, most: float) -> float:
        return a.min_gap(b, most)

    def empty(self, a: Any) -> bool:
        return a.is_empty()

    def done(self) -> None:
        pass


class Browser:
    """worker.js puts the module where `from js import` finds it."""

    def __init__(self) -> None:
        from js import manifold
        from pyodide.ffi import to_js

        self.M, self.X, self.js, self.kept = manifold.Manifold, manifold.CrossSection, to_js, []

    def _(self, x: Any) -> Any:
        self.kept.append(x)
        return x

    def pull(self, polys: list[Poly], h: float, twist: float = 0, top: float = 1) -> Any:
        return self._(self.M.extrude(self.js(polys), h, max(1, ceil(abs(twist) / 4)) if twist else 0, twist, self.js([top, top])))

    def spin(self, poly: Poly, n: int) -> Any:
        return self._(self.M.revolve(self.js([poly]), n))

    def join(self, xs: list) -> Any:
        return xs[0] if len(xs) == 1 else self._(self.M.union(self.js(xs)))

    def cut(self, a: Any, xs: list) -> Any:
        return self._(self.M.difference(self.js([a, *xs])))

    def both(self, a: Any, b: Any) -> Any:
        return self._(self.M.intersection(self.js([a, b])))

    def hull(self, xs: list) -> Any:
        return self._(self.M.hull(self.js(xs)))

    def put(self, a: Any, turn: tuple, at: tuple) -> Any:
        return self._((self._(a.rotate(self.js(list(turn)))) if any(turn) else a).translate(self.js(list(at))))

    def flip(self, a: Any, axis: str) -> Any:
        return self._(a.mirror(self.js([1, 0, 0] if axis == "x" else [0, 1, 0])))

    def slice(self, a: Any, z: float) -> Any:
        return self._(a.slice(z))

    def shadow(self, a: Any) -> list[Poly]:
        return self.polys(self._(a.project()))

    def polys(self, s: Any) -> list[Poly]:
        return [[(float(x), float(y)) for x, y in p] for p in s.toPolygons().to_py()]

    def grown(self, s: Any, by: float) -> Any:
        return self._(s.offset(by))

    def less(self, a: Any, b: Any) -> Any:
        return self._(a.subtract(b))

    def common(self, a: Any, b: Any) -> Any:
        return self._(a.intersect(b))

    def flat(self, polys: list[Poly]) -> Any:
        return self._(self.X.new(self.js(polys)))

    def tris(self, a: Any) -> Tri:
        m = a.getMesh()
        n, v, t = m.numProp, m.vertProperties.to_py().tolist(), m.triVerts.to_py().tolist()
        return [(v[i], v[i + 1], v[i + 2]) for i in range(0, len(v), n)], [(t[i], t[i + 1], t[i + 2]) for i in range(0, len(t), 3)]

    def bounds(self, a: Any) -> tuple[float, ...]:
        b = a.boundingBox()
        return (*b.min.to_py(), *b.max.to_py())

    def pieces(self, a: Any) -> int:
        return len([self._(x) for x in a.decompose()])

    def gap(self, a: Any, b: Any, most: float) -> float:
        return a.minGap(b, most)

    def empty(self, a: Any) -> bool:
        return a.isEmpty()

    def done(self) -> None:
        for x in self.kept:
            x.delete()
        self.kept = []


def engine() -> Native | Browser:
    if sys.platform == "emscripten":
        return Browser()
    try:
        return Native()
    except ImportError as e:
        raise RuntimeError("Drawing things needs: pip install manifold3d") from e


def volume(t: Tri) -> tuple[float, tuple[float, float, float]]:
    """mm³, and the middle of its weight."""
    v, f = t
    total, c = 0.0, [0.0, 0.0, 0.0]
    for i, j, k in f:
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = v[i], v[j], v[k]
        q = (ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)) / 6
        total += q
        c[0] += q * (ax + bx + cx) / 4
        c[1] += q * (ay + by + cy) / 4
        c[2] += q * (az + bz + cz) / 4
    return (total, tuple(x / total for x in c)) if total else (0.0, (0.0, 0.0, 0.0))  # type: ignore[return-value]


def area(t: Tri) -> float:
    return sum(hypot3(normal(t, f)) for f in t[1]) / 2


def normal(t: Tri, f: tuple[int, int, int]) -> tuple[float, float, float]:
    """As long as twice the triangle's area."""
    (ax, ay, az), (bx, by, bz), (cx, cy, cz) = (t[0][i] for i in f)
    ux, uy, uz, vx, vy, vz = bx - ax, by - ay, bz - az, cx - ax, cy - ay, cz - az
    return uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx


def hypot3(v: tuple[float, float, float]) -> float:
    return (v[0] ** 2 + v[1] ** 2 + v[2] ** 2) ** 0.5
