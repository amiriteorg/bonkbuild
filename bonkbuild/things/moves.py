"""What turns or slides: every place it passes through is looked at, not only the one it is drawn in.

A move goes from 0 to 1. Its joints say how far each piece has turned or slid by then. A piece in several joints goes through them in order, so
a shin turns at its knee first and is then carried along by its thigh.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import asin, atan2, ceil, cos, degrees, hypot, radians, sin
from typing import Any

from ..looks.kit import Matrix, mul, on, rpy
from . import kernel
from .draw import Made
from .model import Joint, Move, Thing
from .sums import names, value

FINE = 4.0  # mm that nothing moves further than between two places we look at
FEW, MANY = 12, 72
CUTS = 900  # pairs of pieces we compare for one move
DEEP = 0.12  # mm. A round shaft in a hole of the same size has flat sides here, which overlap by less
SPARE = 1.5  # what a motor should have more than it needs: friction, getting it going, a tired battery
SHOWN = 25  # places for the page to draw, or more when something spins
Spot6 = tuple[float, ...]
Place = tuple[Matrix, list[float]]  # how it is turned, and where
Key = tuple[str, int]  # piece and copy


@dataclass
class Motion:
    """One move, worked out."""

    label: str
    loop: bool
    unit: str  # of the first joint
    span: tuple[float, float]  # the least and the most the first joint goes to, in ° or mm
    shown: list[tuple[float, dict[Key, Place]]] = field(default_factory=list)  # how far the first joint is, and where each piece is then
    steps: int = 0
    hop: float = 0  # mm that the fastest point moves between two of them
    hit: tuple[float, str, str, float, tuple[float, ...]] | None = None  # how far, which two, how deep in mm, and the box they share
    hits: int = 0
    first: int = 0
    skipped: bool = False
    off: set[Key] = field(default_factory=set)  # taken off before it moves
    without: list[str] = field(default_factory=list)  # what those are called
    needs: list[tuple[Joint, float, float | None]] = field(default_factory=list)  # the most each joint has to push with, and what it has


def _about(axis: tuple[float, ...], a: float) -> Matrix:
    x, y, z = axis
    c, s = cos(radians(a)), sin(radians(a))
    d = 1 - c
    return [[c + x * x * d, x * y * d - z * s, x * z * d + y * s],
            [y * x * d + z * s, c + y * y * d, y * z * d - x * s],
            [z * x * d - y * s, z * y * d + x * s, c + z * z * d]]  # fmt: skip


def angles(m: Matrix) -> tuple[float, float, float]:
    """The turn around x, then y, then z, that `at` of a piece is written in."""
    y = -asin(max(-1.0, min(1.0, m[2][0])))
    if abs(m[2][0]) < 0.999999:
        return degrees(atan2(m[2][1], m[2][2])), degrees(y), degrees(atan2(m[1][0], m[0][0]))
    return degrees(atan2(-m[1][2], m[1][1])), degrees(y), 0.0


class _Way:
    """A move with its joints worked out as far as they don't change."""

    def __init__(self, move: Move, known: dict[str, float], made: list[Made]) -> None:
        self.move, self.known, self.at = move, known, {}
        spot = lambda s: tuple(value(v, known) for v in s)  # noqa: E731
        self.joints = []
        there = {m.piece.id: m for m in made}
        for j in move.joints:
            axis, long = spot(j.axis), hypot(*spot(j.axis))
            if long < 1e-6:
                raise ValueError(f"{move.label}: the `axis` of a joint can't be 0, 0, 0")
            keys: list[Key] = []
            for name in j.pieces:
                id, _, no = name.partition(".")
                if (m := there.get(id)) is None:
                    continue  # this size of the thing doesn't have it
                if m.piece.apart:
                    raise ValueError(f"{move.label}: {m.piece.label} is `apart`, so it can't be what moves")
                if no and int(no) > len(m.placed):
                    raise ValueError(f"{move.label}: there is no `{name}`. {m.piece.label} is there {len(m.placed)} times")
                keys += [(id, int(no) - 1)] if no else [(id, i) for i in range(len(m.placed))]
            self.joints.append((j, tuple(a / long for a in axis), list(spot(j.at)), keys))
        self.off = {(id, i) for name in move.off for id, _, no in [name.partition(".")] if id in there
                    for i in ([int(no) - 1] if no.isdigit() else range(len(there[id].placed)))}  # fmt: skip
        self.of: dict[Key, list[int]] = {}
        for n, (*_, keys) in enumerate(self.joints):
            for k in keys:
                if k not in self.off:
                    self.of.setdefault(k, []).append(n)

    def by(self, n: int, way: float) -> float:
        j = self.joints[n][0]
        v = value(j.by, self.known | {"way": way})
        return v if "way" in names(j.by) else v * way

    def carried(self, joints: list[int], way: float) -> Place:
        turn, at = [[1.0, 0, 0], [0, 1.0, 0], [0, 0, 1.0]], [0.0, 0.0, 0.0]
        for n in joints:
            j, axis, c, _ = self.joints[n]
            by = self.by(n, way)
            if j.how == "slide":
                at = [p + a * by for p, a in zip(at, axis, strict=True)]
            else:
                r = _about(axis, by)
                turn, at = mul(r, turn), [p + q for p, q in zip(on(r, tuple(a - b for a, b in zip(at, c, strict=True))), c, strict=True)]
        return turn, at

    def place(self, joints: list[int], way: float, rest: Spot6) -> Place:
        turn, at = self.carried(joints, way)
        return mul(turn, rpy(*rest[3:])), [p + q for p, q in zip(on(turn, rest[:3]), at, strict=True)]


def _corners(b: tuple[float, ...]) -> list[tuple[float, float, float]]:
    return [(b[i], b[1 + j], b[2 + k]) for i in (0, 3) for j in (0, 3) for k in (0, 3)]


def _set(p: Place, v: tuple[float, ...]) -> list[float]:
    return [a + b for a, b in zip(on(p[0], v), p[1], strict=True)]


def _far(w: _Way, rest: dict[Key, Spot6], box: dict[Key, tuple[float, ...]]) -> float:
    """mm that the fastest point goes in all."""
    most, n = 0.0, 24
    for k, joints in w.of.items():
        c = _corners(box[k])
        spots = [[_set(w.place(joints, i / n, rest[k]), v) for v in c] for i in range(n + 1)]
        most = max(most, *(sum(hypot(*(p - q for p, q in zip(spots[i][v], spots[i + 1][v], strict=True))) for i in range(n)) for v in range(8)))
    return most


def _deep(k: Any, a: Any, b: Any) -> tuple[float, tuple[float, ...]]:
    """How thick the room is that both of them take, and the box around it."""
    both = k.both(a, b)
    if k.empty(both):
        return 0.0, ()
    t = k.tris(both)
    v, skin = kernel.volume(t)[0], kernel.area(t)
    return (2 * v / skin if v > 0.5 and skin else 0.0), k.bounds(both)


def moved(k: Any, thing: Thing, known: dict[str, float], made: list[Made], grams: dict[str, float]) -> list[Motion]:
    """Every move from its start to its end."""
    return [m for move in thing.moves if (m := _moved(k, move, known, made, grams))]


def _moved(k: Any, move: Move, known: dict[str, float], made: list[Made], grams: dict[str, float]) -> Motion | None:
    w = _Way(move, known, made)
    if not w.of:
        return None
    solid = {m.piece.id: m.solid for m in made}
    label = {m.piece.id: m.piece.label for m in made}
    rest = {(m.piece.id, i): q for m in made if not m.piece.apart for i, (_, q) in enumerate(m.placed) if (m.piece.id, i) not in w.off}
    still = {(m.piece.id, i): s for m in made if not m.piece.apart for i, (s, _) in enumerate(m.placed) if (m.piece.id, i) not in w.off}
    own = {m.piece.id: k.bounds(m.solid) for m in made}
    box = {q: k.bounds(s) for q, s in still.items()}
    first = w.joints[0][0]
    goes = [w.by(0, i / 48) for i in range(49)]
    out = Motion(move.label, move.loop, " mm" if first.how == "slide" else "°", (min(goes), max(goes)), off=w.off)
    out.without = list(dict.fromkeys(label[id] for id, _ in sorted(w.off)))
    travel = _far(w, rest, {q: own[q[0]] for q in w.of})
    out.steps = max(FEW, min(MANY, ceil(travel / FINE)))
    keys = list(rest)
    pairs = [(a, b) for i, a in enumerate(keys) for b in keys[i + 1 :] if w.of.get(a) != w.of.get(b)]
    # Two that share room as they are drawn are the business of another check
    pairs = [(a, b) for a, b in pairs if not _near(box[a], box[b]) or _deep(k, still[a], still[b])[0] <= DEEP]
    done, worst = 0, 0.0
    for i in range(out.steps + (0 if move.loop else 1)):
        way = i / out.steps
        now: dict[Key, Any] = {}
        around: dict[Key, tuple[float, ...]] = {}
        for q, joints in w.of.items():
            turn, at = w.place(joints, way, rest[q])
            now[q] = k.put(solid[q[0]], angles(turn), tuple(at))
            around[q] = k.bounds(now[q])
        hit = False
        for a, b in pairs:
            if not _near(around.get(a, box[a]), around.get(b, box[b])):
                continue
            done += 1
            if done > CUTS:
                break
            deep, shared = _deep(k, now.get(a, still[a]), now.get(b, still[b]))
            if deep > DEEP:
                hit = True
                if deep > worst:
                    worst, out.hit = deep, (w.by(0, way), label[a[0]], label[b[0]], deep, shared)
        if hit and not out.hits:
            out.first = i
        out.hits += hit
    out.skipped = done > CUTS
    out.hop = travel / out.steps
    out.needs = _needs(w, rest, {m.piece.id: kernel.volume(m.mesh)[1] for m in made}, grams)
    turned = max((abs(w.by(i, q / 24) - w.by(i, (q - 1) / 24)) * 24 for i, (j, *_) in enumerate(w.joints) if j.how == "turn" for q in range(1, 25)), default=0)
    n = max(SHOWN - 1, min(SHOWN * 10, ceil(turned / 60)))  # the page turns each piece the short way from one to the next
    out.shown = [(w.by(0, i / n), {q: w.place(j, i / n, rest[q]) for q, j in w.of.items()}) for i in range(n + 1)]
    return out


def _near(a: tuple[float, ...], b: tuple[float, ...]) -> bool:
    return all(a[i] < b[i + 3] and b[i] < a[i + 3] for i in range(3))


def _needs(w: _Way, rest: dict[Key, Spot6], middle: dict[str, tuple[float, float, float]], grams: dict[str, float]) -> list[tuple[Joint, float, float | None]]:
    """N·m for what turns, N for what slides: held still against the weight of what hangs on it, at its worst place, and the load that was named."""
    out = []
    for n, (j, axis, c, keys) in enumerate(w.joints):
        most = 0.0
        after = [i for i in w.of[keys[0]] if i > n] if keys else []
        for i in range(25):
            way = i / 24
            turn, at = w.carried(after, way)
            a, p = on(turn, axis), _set((turn, at), tuple(c))
            if j.how == "slide":
                need = sum(grams[id] for id, _ in keys) / 1000 * 9.81 * a[2]
            else:
                need = 0.0
                for q in keys:
                    x, y, _ = (u - v for u, v in zip(_set(w.place(w.of[q], way, rest[q]), middle[q[0]]), p, strict=True))
                    need += grams[q[0]] / 1000 * 9.81 * (a[1] * x - a[0] * y) / 1000
            most = max(most, abs(need))
        load = 0.0 if j.load is None else value(j.load, w.known)
        out.append((j, most + abs(load), None if j.gives is None else value(j.gives, w.known)))
    return out
