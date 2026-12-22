"""Placement, clearances, centre of mass and inertia, all from the same solids the 3D view draws."""

from __future__ import annotations

from functools import lru_cache
from math import cos, hypot, pi, radians, sin, sqrt

from .schemas import Dims, Part, Solid

FALLBACK = Dims(l=12, w=12, h=5)


def dims(p: Part) -> Dims:
    return p.dimensions_mm or FALLBACK


def box(p: Part, pos: tuple[float, float, float], label: str = "", **kw) -> Solid:
    d = dims(p)
    return Solid(part_id=p.id, label=label or p.name, shape="box", size=(d.l, d.w, d.h), pos=pos,
                 mass_g=kw.pop("mass_g", p.mass_g or 0), **kw)  # fmt: skip


def cog(solids: list[Solid]) -> tuple[float, float, float]:
    m = sum(s.mass_g for s in solids) or 1
    return tuple(sum(s.mass_g * s.pos[i] for s in solids) / m for i in range(3))  # type: ignore[return-value]


def half_extents(s: Solid) -> tuple[float, float, float]:
    a, b, c = (v / 2 for v in s.size)
    if s.pitch_deg:  # rod or box tilted about y
        t = radians(s.pitch_deg)
        a, c = abs(a * cos(t)) + abs(c * sin(t)), abs(a * sin(t)) + abs(c * cos(t))
    if s.yaw_deg and s.shape in ("box", "rod"):
        t = radians(s.yaw_deg)
        a, b = abs(a * cos(t)) + abs(b * sin(t)), abs(a * sin(t)) + abs(b * cos(t))
    return a, b, c


def _corners(s: Solid) -> list[tuple[float, float]]:
    t = radians(s.yaw_deg)
    a, b = s.size[0] / 2, s.size[1] / 2
    return [
        (s.pos[0] + x * cos(t) - y * sin(t), s.pos[1] + x * sin(t) + y * cos(t))
        for x, y in ((a, b), (-a, b), (-a, -b), (a, -b))
    ]


def _seg_dist(p: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / ((dx * dx + dy * dy) or 1)))
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def plan_gap(s: Solid, centre: tuple[float, float], radius: float) -> float:
    """Gap in top view between a solid and a round disc. Negative means they overlap."""
    if s.shape in ("cylinder", "duct"):
        return hypot(s.pos[0] - centre[0], s.pos[1] - centre[1]) - s.size[0] / 2 - radius
    c = _corners(s)
    edges = list(zip(c, c[1:] + c[:1], strict=True))
    inside = all((b[0] - a[0]) * (centre[1] - a[1]) - (b[1] - a[1]) * (centre[0] - a[0]) >= 0 for a, b in edges)
    return -radius if inside else min(_seg_dist(centre, a, b) for a, b in edges) - radius


_RINGS = [(sqrt((i + 0.5) / 5), 2 * pi * (j + 0.5 * (i % 2)) / 12) for i in range(5) for j in range(12)]  # equal areas


def blocked_share(solids: list[Solid], centre: tuple[float, float], radius: float) -> float:
    """Share of a prop's disc with something above or below it, seen from the top."""
    shapes = tuple((s.shape == "cylinder", s.pos[0], s.pos[1], s.size[0] / 2, s.size[1] / 2, radians(s.yaw_deg)) for s in solids)
    return _blocked(shapes, centre, radius)


@lru_cache(maxsize=4096)
def _blocked(shapes: tuple[tuple[bool, float, float, float, float, float], ...], centre: tuple[float, float], radius: float) -> float:
    hit = [False] * len(_RINGS)
    for is_round, x, y, a, b, t in shapes:
        dx, dy = centre[0] - x, centre[1] - y
        if hypot(dx, dy) > radius + hypot(a, b):
            continue
        c, s = cos(t), sin(t)
        for i, (k, w) in enumerate(_RINGS):
            if not hit[i]:
                px, py = dx + radius * k * cos(w), dy + radius * k * sin(w)
                hit[i] = hypot(px, py) <= a if is_round else abs(px * c + py * s) <= a and abs(py * c - px * s) <= b
    return sum(hit) / len(_RINGS)


def _axes(s: Solid) -> list[tuple[float, float]]:
    t = radians(s.yaw_deg)
    return [(cos(t), sin(t)), (-sin(t), cos(t))]


def overlap_mm(a: Solid, b: Solid) -> float:
    """How deep two solids interpenetrate (0 if apart). Boxes by separating axes, cylinders by disc distance."""
    dz = a.size[2] / 2 + b.size[2] / 2 - abs(a.pos[2] - b.pos[2])
    if dz <= 0:
        return 0
    round_a, round_b = a.shape == "cylinder", b.shape == "cylinder"
    if round_b:
        return max(0, min(dz, -plan_gap(a, b.pos[:2], b.size[0] / 2)))
    if round_a:
        return max(0, min(dz, -plan_gap(b, a.pos[:2], a.size[0] / 2)))
    depth = dz
    for ax in _axes(a) + _axes(b):
        pa = [x * ax[0] + y * ax[1] for x, y in _corners(a)]
        pb = [x * ax[0] + y * ax[1] for x, y in _corners(b)]
        d = min(max(pa), max(pb)) - max(min(pa), min(pb))
        if d <= 0:
            return 0
        depth = min(depth, d)
    return depth


def collisions(solids: list[Solid], tolerance: float = 0.3) -> list[tuple[str, str, float]]:
    s = [x for x in solids if x.collides and x.shape in ("box", "cylinder") and not x.pitch_deg]
    out = []
    for i, a in enumerate(s):
        for b in s[i + 1 :]:
            d = overlap_mm(a, b)
            if d > tolerance:
                out.append((a.label, b.label, d))
    return out


def inertia(solids: list[Solid]) -> tuple[float, tuple[float, float, float], list[list[float]]]:
    """(mass kg, centre of mass m, 3x3 inertia about it in kg m2)."""
    c = cog(solids)
    mass = sum(s.mass_g for s in solids) / 1000
    tensor = [[0.0] * 3 for _ in range(3)]
    for s in solids:
        m = s.mass_g / 1000
        if m <= 0:
            continue
        a, b, h = (v / 1000 for v in s.size)
        if s.shape == "cylinder":
            own = [m * (3 * (a / 2) ** 2 + h * h) / 12] * 2 + [m * (a / 2) ** 2 / 2]
        elif s.shape == "duct":
            own = [m * (a / 2) ** 2 / 2 + m * h * h / 12] * 2 + [m * (a / 2) ** 2]
        else:  # box or rod; a turned one uses its bounding extents
            x, y, z = (2 * v / 1000 for v in half_extents(s))
            own = [m * (y * y + z * z) / 12, m * (x * x + z * z) / 12, m * (x * x + y * y) / 12]
        d = [(s.pos[i] - c[i]) / 1000 for i in range(3)]
        r2 = sum(v * v for v in d)
        for i in range(3):
            for j in range(3):
                tensor[i][j] += (own[i] + m * r2 if i == j else 0) - m * d[i] * d[j]
    return mass, tuple(v / 1000 for v in c), tensor  # type: ignore[return-value]
