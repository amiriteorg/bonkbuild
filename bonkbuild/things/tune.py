"""Looks for better sizes. The drawing says which ones only engineering decides, and code tries them, with every check on every try.

It walks one size at a time, in steps that get smaller, and keeps what is better. A try counts only when no check fails and none gets worse,
so the reserve a sum had is still there afterwards. First it repairs what fails, then it improves the aim. A warning that goes away
is worth up to 5 % of the aim, except for a ready thing that was asked for as cheap or as light as possible.
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from math import ceil
from typing import Any

from ..schemas import RequirementsSpec, VerifiedBuild
from .judge import work
from .model import Aim, Better, Size, Thing, Tuned
from .ready import thing_of
from .sums import value

LEAST = 0.8  # of a ready thing's usual size. No check knows how much it wobbles or whether a screw splits it, so it gets no thinner than that
CHEAP = Aim(value="all_usd", label="Price", unit="$", why="You asked for it cheap, so it uses as little material as the checks allow.")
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


def _state(b: VerifiedBuild) -> tuple[int, float, frozenset[str], dict[str, float]]:
    from .build import _far

    warn = [c for c in b.checks if c.status == "WARN"]
    return *_far(b), frozenset(c.id for c in warn), {c.id: abs(c.value - c.limit) / abs(c.limit) for c in warn if c.value is not None and c.limit}


def tune(spec: RequirementsSpec, seconds: float = 90, *, repair: bool = False, say: Callable[[str], None] = lambda _: None) -> RequirementsSpec:
    """The same thing with better sizes. With `repair` it stops as soon as nothing fails any more."""
    from .build import judge

    wish = spec.object
    if not wish:
        return spec
    thing, end = thing_of(wish.model_copy(update={"better": None, "plastic": None})), time.monotonic() + seconds
    if not (sizes := [s for s in free(thing) if s.id not in wish.own]):
        return spec
    aim = thing.aim or LIGHT
    if not wish.drawn:
        sizes = [_near(s) for s in sizes]
        aim = CHEAP if spec.optimize == "cost" else LIGHT.model_copy(update={"why": "You asked for as little as possible, and the checks allow no less."})

    def at(v: dict[str, float]) -> tuple[RequirementsSpec, VerifiedBuild] | None:
        if not wish.drawn:
            s = _chosen(spec, v, aim, Tuned(before=0, after=0, tries=0))
            try:
                return s, judge(s)
            except (ValueError, ZeroDivisionError, OverflowError):
                return None
        t = thing.model_copy(update={"sizes": [s.model_copy(update={"value": v[s.id]}) if s.id in v else s for s in thing.sizes]})
        s = spec.model_copy(update={"object": wish.model_copy(update={"drawn": t})})
        try:
            return s, judge(s)
        except (ValueError, ZeroDivisionError, OverflowError):
            return None

    usual = {s.id: float(s.value) for s in sizes}
    now = usual | {k: v for k, v in (wish.better.sizes if wish.better else {}).items() if k in usual}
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
            same = s[2] <= how[2] and all(v <= how[3].get(k, v) + 0.01 for k, v in s[3].items())
            fewer = wish.drawn is not None and s[2] < how[2]
            good = same and g < goal - abs(goal) * 0.001 or fewer and g < goal + abs(goal) * 0.05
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
    best = _reworded(best[0], {s.id: (usual[s.id], now[s.id]) for s in sizes if s.unit == "mm" and now[s.id] != usual[s.id]}), best[1]
    said = [f"{s.label}: {s.value:g} → {now[s.id]:g} {s.unit}".strip() for s in sizes if now[s.id] != usual[s.id]]
    return _note(best[0], Tuned(before=_sign(aim, first), after=_sign(aim, goal), tries=tries, sizes=said), aim)


PROSE = ("about", "concept", "steps", "care", "goals", "asks", "pieces", "buy", "open", "plan", "sizes")


def _reworded(spec: RequirementsSpec, changed: dict[str, tuple[float, float]]) -> RequirementsSpec:
    """The texts of a drawing say "4 mm plate" where it has 3 mm now. A number that something else still has stays."""
    wish = spec.object
    if not wish or not wish.drawn or not changed:
        return spec
    w = work(wish)
    here = [*(v for k, v in w.numbers.items()), *(x for m in w.made for x in m.size)]
    new = {f"{old:g}": f"{v:g}" for old, v in changed.values() if not any(abs(old - x) < 0.05 for x in here)}
    if not new:
        return spec
    rx = re.compile(rf"(?<![\d.,])({'|'.join(map(re.escape, new))})(?= mm\b)")

    def told(x: Any, key: str = "") -> Any:
        if isinstance(x, str):
            return x if key in ("words", "label", "by", "value") else rx.sub(lambda m: new[m[1]], x)
        if isinstance(x, dict):
            return {k: told(v, k) for k, v in x.items()}
        return [told(v, key) for v in x] if isinstance(x, list | tuple) else x

    raw = wish.drawn.model_dump()
    drawn = Thing.model_validate(raw | {k: told(raw[k]) for k in PROSE})
    return spec.model_copy(update={"object": wish.model_copy(update={"drawn": drawn})})


def _near(s: Size) -> Size:
    """The same size with a lower end that isn't far from what is usual, and in whole millimeters."""
    low = max(s.min or 0, LEAST * float(s.value))
    return s.model_copy(update={"min": low, "only": [v for v in s.only if v >= low]} if s.only else {"min": ceil(low), "whole": True})


def _chosen(spec: RequirementsSpec, sizes: dict[str, float], aim: Aim, t: Tuned) -> RequirementsSpec:
    assert spec.object
    return spec.model_copy(update={"object": spec.object.model_copy(update={"better": Better(sizes=sizes, aim=aim, tuned=t)})})


def _sign(aim: Aim, v: float) -> float:
    return round(-v if aim.most else v, 3)


def _note(spec: RequirementsSpec, t: Tuned, aim: Aim) -> RequirementsSpec:
    assert spec.object
    if spec.object.better:
        return _chosen(spec, spec.object.better.sizes, aim, t)
    assert spec.object.drawn
    drawn: Any = spec.object.drawn.model_copy(update={"tuned": t, "aim": aim})
    return spec.model_copy(update={"object": spec.object.model_copy(update={"drawn": drawn})})
