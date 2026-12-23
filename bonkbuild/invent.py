"""Things nobody has drawn yet. A language model draws them in the language of things/model.py, with parts from the library, and code judges it.

What the model writes is never taken as true: weights, prices and links of bought parts come from the library, everything else is worked out from
the shapes, and what is wrong goes back to it. If it still fails after that, the page says so, like for any other thing.
"""

from __future__ import annotations

import json
import time
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from . import doing
from .library import Item, get
from .library.find import fits, kinds, rated
from .library.scout import scout
from .things import ready
from .things.judge import work
from .things.model import Thing, Wish

TRIES = 5
ENOUGH = 720  # seconds. After that a drawing that isn't perfect is better than another try


class Need(BaseModel):
    search: str = Field(max_length=120)
    why: str = Field("", max_length=300)


class Shopping(BaseModel):
    parts: list[Need] = Field([], max_length=14)
    cant: str = Field("", max_length=300)


class Refused(ValueError):
    """It shouldn't be built from this."""


HARDWARE = {"screw", "nut", "washer", "insert", "bearing", "ring", "oring", "resistor", "capacitor", "cable", "connector"}


def lacking(needs: list[Need]) -> list[str]:
    """What the list has nothing good for, and what is worth a search on the web."""
    out = []
    for n in needs:
        best = rated(n.search, limit=1)
        if not (best and fits(*best[0][1:])) and not HARDWARE & set(kinds(n.search)):
            out.append(f"{n.search}. {n.why}")
    return out


def offer(needs: list[Need], found: list[Item] = (), each: int = 5) -> str:
    """What the list has for every need, for the model that draws, and what was found on the web for the others."""
    out = ["## Found on the web for what the list doesn't have\n" + "\n".join(map(_row, found))] if found else []
    for n in needs:
        rows = [_row(i) for i, _, says in rated(n.search, limit=each) if says >= 0.3]
        out.append(f"## {n.search}\n{n.why}\n" + ("\n".join(rows) or "Nothing in the list."))
    return "\n\n".join(out)


def _row(i: Item) -> str:
    size = " × ".join(f"{v:g}" for v in i.size_mm) + " mm" + (" (round)" if i.round else "") if i.size_mm else "size not listed"
    facts = [size, f"{i.grams:g} g" if i.grams is not None else "weight not listed", f"${i.usd:g}" if i.usd is not None else "price not listed"]
    return f"- `{i.id}`: {i.name}. {', '.join(facts)}. " + "; ".join(f"{k}: {v}" for k, v in list(i.specs.items())[:14])


def fill(thing: Thing) -> tuple[Thing, list[str]]:
    """Bought parts get their numbers from the library, and the rest is marked as an estimate. Also says which parts don't exist."""
    out, bad = [], []
    for p in thing.pieces:
        if p.make not in ("buy", "board"):
            out.append(p.model_copy(update={"part": None, "url": None}))
            continue
        i = get(p.part) if p.part else None
        if p.part and not i:
            bad.append(f"`{p.part}` isn't an id of the parts list. Copy one exactly, or leave `part` out.")
        if not i:
            say = "Its numbers are an estimate, so check them against the data sheet of what you buy." if p.make == "buy" else ""
            out.append(p.model_copy(update={"part": None, "url": None, "note": _join(p.note, say)}))
            continue
        guess = [w for w, v in (("size", i.size_mm), ("weight", i.grams), ("price", i.usd)) if v is None]
        say = f"The {' and '.join(guess)} {'is' if len(guess) == 1 else 'are'} an estimate." if guess else ""
        out.append(p.model_copy(update={
            "url": i.url if i.url.startswith("https://") else None, "note": _join(f"{i.name}.", p.note, say),
            "grams": i.grams if i.grams is not None else p.grams, "usd": i.usd if i.usd is not None else p.usd,
        }))  # fmt: skip
    return thing.model_copy(update={"pieces": out}), bad


def _join(*text: str) -> str:
    return " ".join(dict.fromkeys(t.strip() for t in text if t.strip()))[:400]


def wrong(thing: Thing, wish: Wish, first: bool = True) -> list[str]:
    """What has to be better, in words that help to redraw it."""
    try:
        w = work(wish)
    except (ValueError, ValidationError) as e:
        return [f"It can't be drawn: {e}."]
    out = []
    for m in w.made:
        i = get(m.piece.part) if m.piece.part else None
        if i and i.size_mm and not _fits(sorted(m.size), sorted(i.size_mm)):
            have, want = (" × ".join(f"{v:.0f}" for v in s) for s in (m.size, i.size_mm))
            out.append(f"`{m.piece.id}` is drawn {have} mm, but {i.name} is {want} mm.")
        if m.piece.make in ("buy", "board") and (m.piece.grams is None or m.piece.usd is None):
            out.append(f"`{m.piece.id}` needs `grams` and `usd`, because the list doesn't have them. Estimate them.")
    for c in w.checks:
        if c.status == "FAIL":
            more = " If no honest design reaches this, leave the goal as it is and say so in its `why`." if c.id.startswith("goal_") else ""
            out.append(f"{c.label}: {c.detail}{more}")
        elif first and c.id in ("loose", "thin"):
            out.append(f"{c.label}: {c.detail}")
    if thing.new and not (thing.open and thing.plan):
        out.append("It is `new`, so `open` and `plan` can't be empty.")
    if not thing.goals and not thing.loads and first:
        out.append("It has no `goals` and no `loads`. Turn what the user asked for into sums that can be checked, or say in `about` why nothing can.")
    return out


def _fits(drawn: list[float], real: list[float]) -> bool:
    return all(d >= r * 0.93 - 0.5 and d <= r * 1.2 + 3 for d, r in zip(drawn, real, strict=True))


def examples() -> str:
    return "\n\n".join(json.dumps(ready.get(id).thing.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False) for id in ("phone", "wall_shelf"))


def shop(goal: str, model: Any) -> Shopping:
    from .agents import _agent

    return _agent("shop", Shopping, model).run_sync(f"The goal:\n{goal}").output


def draw(goal: str, wish: Wish, model: Any = None) -> Wish:
    """The wish with a drawing in it. Raises Refused when it shouldn't be built, RuntimeError when no usable drawing came back."""
    from pydantic_ai import ModelRetry, RunContext
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agents import Unusable, _agent

    best: list[tuple[int, Thing]] = []
    start = time.monotonic()
    try:
        doing.say("Listing the parts it needs")
        list_ = shop(goal, model)
        if list_.cant:
            raise Refused(list_.cant)
        missing = lacking(list_.parts)
        if missing:
            doing.say(f"Searching the web for {len(missing)} part{'s' * (len(missing) > 1)} our list doesn't have")
        found = scout(missing, model) if missing else []
        agent = _agent("draw", Thing, model, examples(), retries=TRIES)

        @agent.output_validator
        def check(ctx: RunContext[None], thing: Thing) -> Thing:
            thing, bad = fill(thing)
            bad += wrong(thing, wish.model_copy(update={"drawn": thing, "ready": None}), first=ctx.retry == 0)
            if not any(b.startswith("It can't be drawn") for b in bad):
                best.append((len(bad), thing))
            if bad and ctx.retry < ctx.max_retries and not (best and time.monotonic() - start > ENOUGH):
                doing.say(f"Drawing it again, because the checks found {len(bad)} mistake{'s' * (len(bad) > 1)}. Try {ctx.retry + 2} of {ctx.max_retries + 1}")
                raise ModelRetry("The checks found this. Correct it and send the whole drawing again:\n" + "\n".join(f"- {b}" for b in bad[:12]))
            if not best:
                raise Unusable("It couldn't draw this so that the shapes work out. Say more about its size and what it must do, and try again.")
            return min(best, key=lambda x: x[0])[1]

        bed = " × ".join(f"{v:g}" for v in wish.printer_mm)
        parts = offer(list_.parts, found) or "Nothing has to be bought."
        doing.say("Drawing it, piece by piece")
        thing = agent.run_sync(f"The goal:\n{goal}\n\nThe user's printer: {bed} mm.\n\nParts from the list:\n\n{parts}").output
    except UnexpectedModelBehavior as e:
        if not best:
            raise Unusable("It didn't send a drawing we can use. Try again, or say it in other words.") from e
        thing = min(best, key=lambda x: x[0])[1]
    return wish.model_copy(update={"drawn": thing, "ready": None, "own": {}})

