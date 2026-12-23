"""Looks for better sizes. The drawing says which ones only engineering decides, and code tries them, with every check on every try.

It walks one size at a time, in steps that get smaller, and keeps what is better. A try counts only when no check fails and none gets worse,
so the reserve a sum had is still there afterwards. First it repairs what fails, then it improves the aim. A warning that goes away
is worth up to 5 % of the aim.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from ..schemas import RequirementsSpec, VerifiedBuild
from .judge import work
from .model import Aim, Size, Thing, Tuned
from .sums import value

LIGHT = Aim(value="all_grams", label="Weight", unit="g", why="You didn't say what matters most, so it uses as little material as the checks allow.")


def free(t: Thing) -> list[Size]:
    return [s for s in t.sizes if s.tune and not s.result and isinstance(s.value, (int, float)) and (s.only or s.min is not None and s.max is not None)]


def _nice(s: Size, v: float) -> float:
    if s.only:
        return min(s.only, key=lambda x: abs(x - v))
    v = min(max(v, s.min if s.min is not None else v), s.max if s.max is not None else v)
    return float(round(v)) if s.whole else round(v, 1 if abs(v) >= 2 else 2)


def score(b: VerifiedBuild, aim: Aim) -> float:
    assert b.spec.object
    w = work(b.spec.object)
    v = value(aim.value, w.numbers | {f"all_{k}": x for k, x in w.totals.items()})
    return -v if aim.most else v


def _state(b: VerifiedBuild) -> tuple[int, float, frozenset[str]]:
    from .build import _far

    return (*_far(b), frozenset(c.id for c in b.checks if c.status == "WARN"))


def tune(spec: RequirementsSpec, seconds: float = 90, *, repair: bool = False, say: Callable[[str], None] = lambda _: None) -> RequirementsSpec:
    """The same thing with better sizes. With `repair` it stops as soon as nothing fails any more."""
    from .build import judge

    wish = spec.object
    if not wish or not wish.drawn or not (sizes := [s for s in free(wish.drawn) if s.id not in wish.own]):
        return spec
    thing, end = wish.drawn, time.monotonic() + seconds
    aim = thing.aim or LIGHT

    def at(v: dict[str, float]) -> tuple[RequirementsSpec, VerifiedBuild] | None:
        t = thing.model_copy(update={"sizes": [s.model_copy(update={"value": v[s.id]}) if s.id in v else s for s in thing.sizes]})
        s = spec.model_copy(update={"object": wish.model_copy(update={"drawn": t})})
        try:
            return s, judge(s)
        except (ValueError, ZeroDivisionError, OverflowError):
            return None

    now: dict[str, float] = {s.id: float(s.value) for s in sizes}
    if not (start := at(now)):
        return spec
    best, how, tries = start, _state(start[1]), 1
    try:
        first = goal = score(start[1], aim)
    except (ValueError, ZeroDivisionError, OverflowError):
        return spec
    asked, step = {tuple(now.values())}, 0.25

    def better(b: VerifiedBuild) -> bool:
        nonlocal how, goal
        s, g = _state(b), score(b, aim)
        if s[0] or how[0]:
            good = (s[0], round(s[1], 6)) < (how[0], round(how[1], 6))
        else:
            good = s[2] <= how[2] and g < goal - abs(goal) * 0.001 or s[2] < how[2] and g < goal + abs(goal) * 0.05
        if good:
            how, goal = s, g
        return good

    while step > 0.015 and time.monotonic() < end and not (repair and not how[0]):
        moved = False
        for s in sizes:
            for way in (1, -1):
                while time.monotonic() < end and not (repair and not how[0]):
                    if s.only:
                        some = sorted(s.only)
                        k = some.index(_nice(s, now[s.id])) + way
                        v = some[k] if 0 <= k < len(some) else now[s.id]
                    else:
                        v = _nice(s, now[s.id] + way * max(((s.max or 0) - (s.min or 0)) * step, 1 if s.whole else 0.05))
                    then = now | {s.id: v}
                    if v == now[s.id] or tuple(then.values()) in asked:
                        break
                    asked.add(tuple(then.values()))
                    tries += 1
                    got = at(then)
                    if not got or not better(got[1]):
                        break
                    now, best, moved = then, got, True
                    say(f"Looking for better sizes: {tries} tried")
        if not moved:
            step /= 2
    if best is start:
        return start[0] if repair else _note(start[0], Tuned(before=_sign(aim, first), after=_sign(aim, first), tries=tries), aim)
    if repair:
        return best[0]
    said = [f"{s.label}: {s.value:g} → {now[s.id]:g} {s.unit}".strip() for s in sizes if now[s.id] != s.value]
    return _note(best[0], Tuned(before=_sign(aim, first), after=_sign(aim, goal), tries=tries, sizes=said), aim)


def _sign(aim: Aim, v: float) -> float:
    return round(-v if aim.most else v, 3)


def _note(spec: RequirementsSpec, t: Tuned, aim: Aim) -> RequirementsSpec:
    assert spec.object and spec.object.drawn
    drawn: Any = spec.object.drawn.model_copy(update={"tuned": t, "aim": aim})
    return spec.model_copy(update={"object": spec.object.model_copy(update={"drawn": drawn})})
