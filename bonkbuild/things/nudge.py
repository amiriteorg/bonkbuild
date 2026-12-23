"""Moves parts that overlap by a hair. A model that draws thirty parts gets a millimetre wrong here and there, and code knows by how much.

Bought parts move up to MOST and get a little air. What we make ourselves moves no more than its screw holes forgive. A move stays only when
the whole thing has fewer mistakes than before, or a smaller overlap, and nothing new is wrong. What has to line up, such as a motor and its shaft,
stays where it is.
"""

from __future__ import annotations

import re

from .judge import Clash, Work, work
from .model import Num, Piece, Thing, Wish

MOST, AIR = 2.5, 0.3  # mm
OWN, SNUG = 0.6, 0.1
ROUNDS = 10
# What has to line up with something else. Moved alone it is out of line, and no check sees that.
LINED_UP = re.compile(r"motor|shaft|propell?er|prop\b|gear|bearing|axle|pulley|coupl|hub|rudder|hinge|wheel", re.I)


def _more(v: Num, by: float) -> Num:
    return round(v + by, 2) if isinstance(v, (int, float)) else f"({v}) {'+' if by > 0 else '-'} {abs(by):g}"


def _state(w: Work) -> tuple[int, float]:
    return sum(c.status == "FAIL" for c in w.checks), sum(c.mm3 for c in w.clashes)


def _wrong(w: Work) -> set[tuple[str, ...]]:
    return {(c.id,) for c in w.checks if c.status != "PASS"} | {(c.a, c.b) for c in w.clashes}


def _ways(w: Work, c: Clash) -> list[tuple[str, int, int, float]]:
    """Piece, copy, axis and mm for each way out, bought parts first, the shortest first."""
    kind, out = {m.piece.id: m.piece for m in w.made}, []
    for id, copy, middle in ((c.a, c.copy_a, c.middle_a), (c.b, c.copy_b, c.middle_b)):
        p = kind[id]
        bought = p.make in ("buy", "board")
        if p.step or p.n or LINED_UP.search(p.label) or id in {x.split(".")[0] for q in w.thing.moves for j in q.joints for x in j.pieces}:
            continue
        for axis in range(3):
            wide = c.box[axis + 3] - c.box[axis]
            by = wide + (AIR if bought else SNUG)
            if by <= (MOST if bought else OWN):
                way = 1 if middle[axis] > (c.box[axis] + c.box[axis + 3]) / 2 else -1
                out.append((not bought, by, (id, copy, axis, round(way * by + way * 0.005, 2))))
    return [x[2] for x in sorted(out, key=lambda x: x[:2])]


def nudged(thing: Thing, wish: Wish) -> Thing:
    """The same thing, with small overlaps gone where a small move is all it takes."""

    def at(t: Thing) -> Work | None:
        try:
            return work(wish.model_copy(update={"drawn": t, "ready": None, "own": {}}))
        except (ValueError, ZeroDivisionError, OverflowError):
            return None

    now = at(thing)
    for _ in range(ROUNDS):
        if not now or not now.clashes:
            break
        for c in now.clashes:
            for id, copy, axis, by in _ways(now, c):
                t = thing.model_copy(update={"pieces": [_moved(p, copy, axis, by) if p.id == id else p for p in thing.pieces]})
                then = at(t)
                if then and _state(then) < _state(now) and _wrong(then) <= _wrong(now):
                    thing, now = t, then
                    break
            else:
                continue
            break
        else:
            break
    return thing


def _moved(p: Piece, copy: int, axis: int, by: float) -> Piece:
    spots = [tuple(_more(v, by) if (i, j) == (copy, axis) else v for j, v in enumerate(spot)) for i, spot in enumerate(p.at)]
    return p.model_copy(update={"at": spots})
