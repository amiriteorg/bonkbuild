"""A printable case for a system: a box with a place for every part, and a lid with the openings it needs.

Drawn from upright boxes only, so it works in the browser without a CAD kernel. The mesh is closed and every edge
is shared by exactly two faces.
"""

from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass, field
from math import sqrt
from typing import Literal

WALL, FLOOR, LID = 2.4, 2.0, 2.4
FIT = 0.4  # air around a part
RIB, RIB_H, RIB_L = 1.2, 3.0, 6.0  # the corners that hold a part in place
GAP = 2 * (FIT + RIB) + 1.6  # between two parts
POST = 8.0  # corner posts for the screws
WIRES = 8.0  # room for cables between the floor parts and the lid parts
PLA = 0.00124  # g per mm3
Box = tuple[float, float, float, float, float, float]  # x0, y0, z0, x1, y1, z1


@dataclass
class Item:
    part_id: str
    label: str
    size: tuple[float, float, float]
    place: Literal["inside", "lid"]
    window: tuple[float, float] | None = None
    port: tuple[float, float] | None = None  # opening in the wall at its end: width, height
    port_z: float | None = None  # its middle over the part's underside, if that isn't half its height
    vent: bool = False
    x: float = 0  # its middle, from the middle of the case
    y: float = 0
    turned: bool = False

    @property
    def plan(self) -> tuple[float, float]:
        return (self.size[1], self.size[0]) if self.turned else self.size[:2]


@dataclass
class Case:
    inner: tuple[float, float, float]
    items: list[Item] = field(default_factory=list)
    cables: int = 0  # how many things outside need a hole

    @property
    def outer(self) -> tuple[float, float, float]:
        x, y, z = self.inner
        return x + 2 * WALL, y + 2 * WALL, z + FLOOR + LID

    @property
    def mass_g(self) -> float:
        """Walls, floor and lid. The mesh weighs within a few percent of it, which a test checks."""
        x, y, z = self.inner
        a, b, _ = self.outer
        holes = sum(i.window[0] * i.window[1] for i in self.items if i.window)
        ribs = len(self.items) * 4 * (2 * RIB_L * RIB) * RIB_H
        return PLA * (a * b * (FLOOR + LID) + 2 * (a + y) * WALL * z - holes * LID + 4 * POST**2 * z * 0.9 + ribs + 2 * (x + y - 4 * POST) * 3.6)

    def z(self, i: Item) -> float:
        """Height of a part's middle over the table."""
        return FLOOR + i.size[2] / 2 + 0.2 if i.place == "inside" else FLOOR + self.inner[2] - i.size[2] / 2 - 0.2


def _rows(items: list[Item], length: float, start: float) -> tuple[float, float] | None:
    """Fill rows of at most `length`. Those with an opening each start one. Returns the size it took."""
    rows: list[list[Item]] = [[i] for i in items if i.port]
    for i in sorted((i for i in items if not i.port), key=lambda i: (i.vent, -i.size[0] * i.size[1])):
        i.turned = False
        if i.size[0] > length - 2 * start:
            i.turned = True
        for r in rows:
            if sum(k.plan[0] + GAP for k in r) + i.plan[0] <= length - 2 * start:
                r.append(i)
                break
        else:
            rows.append([i])
    wide = max((sum(k.plan[0] + GAP for k in r) - GAP for r in rows), default=0)
    if wide > length - 2 * start:
        return None
    y = 0.0
    for r in rows:
        deep, x = max(k.plan[1] for k in r), 0.0
        for k in r:
            k.x, k.y = x + k.plan[0] / 2, y + deep / 2
            x += k.plan[0] + GAP
        y += deep + GAP
    return wide, y - GAP if rows else 0.0


def design(items: list[Item], cables: int) -> Case:
    """The smallest box that takes them all, not longer than twice its width if that can be helped."""
    floor, lid = [i for i in items if i.place == "inside"], [i for i in items if i.place == "lid"]
    area = sum((i.size[0] + GAP) * (i.size[1] + GAP) for i in floor)
    longest = max([max(i.size[:2]) for i in items] + [30])
    best: tuple[float, float, float] | None = None
    tries = sorted({round(longest * k + 6) for k in (1, 1.15, 1.3, 1.5, 1.8, 2.2)} | {round(sqrt(area) * k + 6) for k in (1.1, 1.35, 1.6, 2)})
    for length in tries:
        a, b = _rows(floor, length, 1.0), _rows(lid, length, 3.0)
        if a is None or b is None:
            continue
        x = max(a[0] + 2, b[0] + 6, 2 * POST + 12)
        y = max(a[1], b[1], 14) + 2 * POST + 2
        cost = x * y * max(1, max(x, y) / min(x, y) / 2)
        if best is None or cost < best[0]:
            best = (cost, length, x)
    if best is None:
        raise ValueError("no case fits these parts")
    a, b = _rows(floor, best[1], 1.0), _rows(lid, best[1], 3.0)
    x, y = best[2], max(a[1], b[1], 14) + 2 * POST + 2  # type: ignore[index]
    for i in floor:  # openings are in the left wall, so those rows start there
        i.x, i.y = i.x - x / 2 + 1, i.y - a[1] / 2  # type: ignore[index]
    for i in lid:
        i.x, i.y = i.x - (x / 2 - 2 if any(k.port for k in lid) else b[0] / 2), i.y - b[1] / 2  # type: ignore[index]
    h = max((i.size[2] for i in floor), default=0) + WIRES + max((i.size[2] for i in lid), default=0)
    return Case((round(x, 1), round(y, 1), round(max(h, 14), 1)), items, cables)


# ------------------------------------------------------------------------- the two bodies


def _corners(i: Item, z0: float, z1: float) -> list[Box]:
    (w, d), out = i.plan, []
    a, b = w / 2 + FIT, d / 2 + FIT
    k = min(RIB_L, a * 0.7, b * 0.7)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x0, y0 = i.x + sx * a, i.y + sy * b
            if i.port and sx < 0:  # that end stands against the wall
                continue
            out.append((*_span(x0 - sx * k, x0 + sx * RIB, y0, y0 + sy * RIB), z0, z1))
            out.append((*_span(x0, x0 + sx * RIB, y0 - sy * k, y0 + sy * RIB), z0, z1))
    return [(b[0], b[2], b[4], b[1], b[3], b[5]) for b in out]


def _span(a: float, b: float, c: float, d: float) -> tuple[float, float, float, float]:
    return min(a, b), max(a, b), min(c, d), max(c, d)


def _posts(c: Case) -> list[tuple[float, float]]:
    x, y, _ = c.inner
    return [(sx * (x - POST) / 2, sy * (y - POST) / 2) for sx in (-1, 1) for sy in (-1, 1)]


def body(c: Case) -> list[tuple[bool, Box]]:
    """In order: True adds a box, False takes one away. Stands on z = 0."""
    x, y, z = c.inner
    a, b, top = x / 2 + WALL, y / 2 + WALL, FLOOR + z
    ops: list[tuple[bool, Box]] = [(True, (-a, -b, 0, a, b, top)), (False, (-x / 2, -y / 2, FLOOR, x / 2, y / 2, top))]
    for i in c.items:
        if i.place == "inside":
            ops += [(True, k) for k in _corners(i, FLOOR, FLOOR + min(RIB_H, i.size[2]))]
    for px, py in _posts(c):
        h = POST / 2
        ops += [(True, (px - h, py - h, FLOOR, px + h, py + h, top)), (False, (px - 1.3, py - 1.3, top - 12, px + 1.3, py + 1.3, top))]
    for i in c.items:
        if i.port:
            w, h = i.port
            under = FLOOR if i.place == "inside" else c.z(i) - i.size[2] / 2
            mid = under + (i.size[2] / 2 if i.port_z is None else i.port_z)
            z0, z1 = max(FLOOR + 0.4, mid - h / 2), mid + h / 2
            ops.append((False, (-a, i.y - w / 2, z0, -x / 2, i.y + w / 2, z1)))
    n = min(c.cables, max(1, int((y - 2 * POST) // 8)))
    for k in range(n):  # in the right wall, open at the top, so a cable with a plug can be laid in
        yy = (k - (n - 1) / 2) * 8
        ops.append((False, (x / 2, yy - 2.5, top - 6, a, yy + 2.5, top)))
    if any(i.vent for i in c.items):
        for k in range(m := int((x - 2 * POST - 4) // 6)):
            xx = (k - (m - 1) / 2) * 6
            for side in (-1, 1):
                ops.append((False, (xx - 1.2, *sorted((side * y / 2, side * b))[:1], FLOOR + 4, xx + 1.2, *sorted((side * y / 2, side * b))[1:], top - 5)))
    return ops


def lid(c: Case) -> list[tuple[bool, Box]]:
    """Upside down, as it is printed: the outside lies on z = 0."""
    x, y, _ = c.inner
    a, b = x / 2 + WALL, y / 2 + WALL
    ops: list[tuple[bool, Box]] = [(True, (-a, -b, 0, a, b, LID))]
    e, t, h = 0.3, 1.2, LID + 3
    px, py = x / 2 - POST - 1, y / 2 - POST - 1
    for s in (-1, 1):  # a lip between the posts keeps it from sliding
        y0, y1 = sorted((s * (y / 2 - e), s * (y / 2 - e - t)))
        x0, x1 = sorted((s * (x / 2 - e), s * (x / 2 - e - t)))
        ops += [(True, (-px, y0, LID, px, y1, h)), (True, (x0, -py, LID, x1, py, h))]
    for i in c.items:
        if i.place != "lid":
            continue
        flip = Item(i.part_id, i.label, i.size, "lid", port=i.port, x=i.x, y=-i.y, turned=i.turned)  # mirrored, because it is printed face down
        ops += [(True, k) for k in _corners(flip, LID, LID + min(RIB_H, i.size[2]))]
        if i.window:
            w, d = (i.window[1], i.window[0]) if i.turned else i.window
            ops.append((False, (i.x - w / 2, -i.y - d / 2, 0, i.x + w / 2, -i.y + d / 2, LID)))
    ops += [(False, (qx - 1.7, qy - 1.7, 0, qx + 1.7, qy + 1.7, LID)) for qx, qy in _posts(c)]
    return ops


# --------------------------------------------------------------------------------- mesh

Mesh = tuple[list[tuple[float, float, float]], list[tuple[int, int, int]]]


def mesh(ops: list[tuple[bool, Box]]) -> Mesh:
    """One closed surface around everything that is left. Flat faces are cut into rectangles, and each rectangle is
    a fan around its middle that uses every corner lying on its sides, so neighbors always meet edge to edge."""
    grid = [sorted({round(v, 3) for _, b in ops for v in (b[k], b[k + 3])}) for k in range(3)]
    nx, ny, nz = (len(g) - 1 for g in grid)
    full = bytearray(nx * ny * nz)
    for add, b in ops:
        (i0, i1), (j0, j1), (k0, k1) = ((bisect_left(grid[k], round(b[k], 3)), bisect_left(grid[k], round(b[k + 3], 3))) for k in range(3))
        run = (b"\x01" if add else b"\x00") * max(0, i1 - i0)
        for k in range(k0, k1):
            for j in range(j0, j1):
                at = (k * ny + j) * nx
                full[at + i0 : at + i1] = run
    n, step = (nx, ny, nz), (1, nx, nx * ny)
    rects: list[tuple[int, bool, int, int, int, int, int]] = []  # axis, facing up, plane, u0, u1, v0, v1
    for ax in range(3):
        u, v = (ax + 1) % 3, (ax + 2) % 3
        for up in (False, True):
            for w in range(n[ax]):
                seen = {}
                for q in range(n[v]):
                    for p in range(n[u]):
                        at = w * step[ax] + p * step[u] + q * step[v]
                        nb = w + 1 if up else w - 1
                        if full[at] and not (0 <= nb < n[ax] and full[at + (step[ax] if up else -step[ax])]):
                            seen[(p, q)] = True
                while seen:
                    p, q = next(iter(seen))
                    p1 = p
                    while (p1, q) in seen:
                        p1 += 1
                    q1 = q + 1
                    while all((i, q1) in seen for i in range(p, p1)):
                        q1 += 1
                    for j in range(q, q1):
                        for i in range(p, p1):
                            del seen[(i, j)]
                    rects.append((ax, up, w + up, p, p1, q, q1))
    on: dict[tuple[int, int, int], set[int]] = {}  # every grid line that runs along an axis -> corners on it

    def put(pt: list[int]) -> None:
        for a in range(3):
            on.setdefault((a, pt[(a + 1) % 3], pt[(a + 2) % 3]), set()).add(pt[a])

    def at3(ax: int, w: int, p: int, q: int) -> list[int]:
        pt = [0, 0, 0]
        pt[ax], pt[(ax + 1) % 3], pt[(ax + 2) % 3] = w, p, q
        return pt

    for ax, _, w, p0, p1, q0, q1 in rects:
        for p in (p0, p1):
            for q in (q0, q1):
                put(at3(ax, w, p, q))
    lines = {k: sorted(v) for k, v in on.items()}

    def along(a: list[int], b: list[int]) -> list[tuple[int, int, int]]:
        """Corners from a to b, without b."""
        ax = next(k for k in range(3) if a[k] != b[k])
        row = lines[(ax, a[(ax + 1) % 3], a[(ax + 2) % 3])]
        lo, hi = sorted((a[ax], b[ax]))
        got = row[bisect_left(row, lo) : bisect_left(row, hi) + 1]
        out = []
        for t in got if a[ax] < b[ax] else reversed(got):
            pt = list(a)
            pt[ax] = t
            out.append(tuple(pt))
        return out[:-1]  # type: ignore[return-value]

    verts: list[tuple[float, float, float]] = []
    index: dict = {}
    faces: list[tuple[int, int, int]] = []

    def vert(key, xyz: tuple[float, float, float]) -> int:
        if key not in index:
            index[key] = len(verts)
            verts.append(xyz)
        return index[key]

    for r in rects:
        ax, up, w, p0, p1, q0, q1 = r
        c = [at3(ax, w, p, q) for p, q in ((p0, q0), (p1, q0), (p1, q1), (p0, q1))]
        if not up:
            c.reverse()
        loop = [k for i in range(4) for k in along(c[i], c[(i + 1) % 4])]
        ids = [vert(k, tuple(grid[a][k[a]] for a in range(3))) for k in loop]  # type: ignore[arg-type]
        if len(ids) == 4:
            faces += [(ids[0], ids[1], ids[2]), (ids[0], ids[2], ids[3])]
            continue
        m = tuple((grid[a][c[0][a]] + grid[a][c[2][a]]) / 2 for a in range(3))
        mid = vert(("m", *r), m)  # type: ignore[arg-type]
        faces += [(mid, ids[i], ids[(i + 1) % len(ids)]) for i in range(len(ids))]
    return verts, faces


def volume(m: Mesh) -> float:
    v, f = m
    return sum(v[a][0] * (v[b][1] * v[c][2] - v[c][1] * v[b][2]) - v[a][1] * (v[b][0] * v[c][2] - v[c][0] * v[b][2])
               + v[a][2] * (v[b][0] * v[c][1] - v[c][0] * v[b][1]) for a, b, c in f) / 6  # fmt: skip


def stl(m: Mesh, name: str) -> str:
    v, f = m
    out = [f"solid {name}"]
    for t in f:
        p, q, r = (v[i] for i in t)
        a, b = [q[i] - p[i] for i in range(3)], [r[i] - p[i] for i in range(3)]
        nrm = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        k = sqrt(sum(x * x for x in nrm)) or 1
        out.append("facet normal {:g} {:g} {:g}\nouter loop".format(*(round(x / k) for x in nrm)))
        out += ["vertex {:g} {:g} {:g}".format(*(round(x, 3) for x in w)) for w in (p, q, r)]
        out.append("endloop\nendfacet")
    return "\n".join(out) + f"\nendsolid {name}\n"
