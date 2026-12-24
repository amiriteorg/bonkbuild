"""The things that are ready to make, one YAML file each in things/, and how a goal picks one and sets its sizes."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache, cached_property, lru_cache
from pathlib import Path
from typing import Any

import yaml

from .model import Size, Thing, Wish
from .sums import value

NUM = r"(\d+(?:[.,]\d+)?)"
MM = {"mm": 1, "cm": 10, "m": 1000, "in": 25.4, "inch": 25.4, "inches": 25.4, '"': 25.4, "ft": 304.8, "feet": 304.8, "foot": 304.8, "'": 304.8}
KG = {"kg": 1, "kilos": 1, "kilo": 1, "g": 0.001, "gram": 0.001, "grams": 0.001, "lb": 0.4536, "lbs": 0.4536, "pounds": 0.4536}
LEN = r"(?:(mm|cm|m|inch(?:es)?|in|\"|ft|feet|foot|')(?![a-z]))"
UNITS = {"mm": (LEN, MM), "kg": (r"(kg|kilos?|g|grams?|lbs?|pounds)\b", KG), "°": (r"(°|degrees?|deg)", {}), "L": (r"(l|liters?|litres?)\b", {}),
         "min": (r"(minutes?|mins?|hours?|hrs?|h)\b", {"hour": 60, "hours": 60, "hr": 60, "hrs": 60, "h": 60}), "mAh": (r"(mah|ah)\b", {"ah": 1000}),
         "h": (r"(h|hours?|days?)\b", {"day": 24, "days": 24}), "in": (r"(\"|inch(?:es)?|in)(?![a-z])", {})}  # fmt: skip


@dataclass
class Ready:
    id: str
    words: str
    make: Callable[[tuple[tuple[str, float], ...]], Thing]  # from the sizes the user set
    ignore: str = ""
    tell: list[list[str]] = field(default_factory=list)  # what people ask of it that it doesn't do: words, and the answer
    xyz: list[str] = field(default_factory=list)
    usual: list[tuple[str, dict[str, Any], str]] = field(default_factory=list)  # words that say how big it is without a number: sizes, and why
    also: Callable[[dict[str, float]], dict[str, str]] | None = None  # files that only this thing has

    @cached_property
    def thing(self) -> Thing:
        """As it is when nobody asks for anything special."""
        return self.make(())


def _folder() -> Path:
    here = Path(__file__).resolve().parents[1]
    repo = here.parent / "things"
    return repo if repo.is_dir() else here / "_data" / "things"


def _always(t: Thing) -> Callable[[tuple[tuple[str, float], ...]], Thing]:
    return lambda _: t


@lru_cache(maxsize=64)
def _lift(own: tuple[tuple[str, float], ...]) -> Thing:
    from . import lift

    return lift.thing(dict(own))


def _lift_files(own: dict[str, float]) -> dict[str, str]:
    from . import lift

    return {"ardupilot.param": lift.settings(own)}


@lru_cache(maxsize=64)
def _fpv(own: tuple[tuple[str, float], ...]) -> Thing:
    from . import fpv

    return fpv.thing(dict(own))


def _fpv_files(own: dict[str, float]) -> dict[str, str]:
    from . import fpv

    return {"ardupilot.param": fpv.settings(own)}


MADE_BY = {"lift": (_lift, _lift_files), "fpv": (_fpv, _fpv_files)}  # things whose parts change with what is asked of them, so code draws them


@cache
def all_ready() -> dict[str, Ready]:
    out = {}
    for p in sorted(_folder().glob("*.yaml")):
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
        make, also = MADE_BY[d["made_by"]] if "made_by" in d else (_always(Thing.model_validate(d["thing"])), None)
        out[p.stem] = Ready(p.stem, d["words"], make, d.get("ignore", ""), d.get("tell", []), d.get("xyz", []),
                            [(rx, set_, say) for rx, set_, say in d.get("usual", [])], also)
    return out


def get(id: str) -> Ready:
    try:
        return all_ready()[id]
    except KeyError:
        raise ValueError(f"there is no ready thing called {id!r}") from None


def thing_of(wish: Wish) -> Thing:
    t = wish.drawn or get(wish.ready or "").make(tuple(sorted(wish.own.items())))
    if wish.better and not wish.drawn:
        new = {k: v for k, v in wish.better.sizes.items() if k not in wish.own}
        t = t.model_copy(update={"sizes": [s.model_copy(update={"value": new[s.id]}) if s.id in new else s for s in t.sizes],
                                 "aim": wish.better.aim, "tuned": wish.better.tuned})  # fmt: skip
    if not wish.plastic:
        return t
    return t.model_copy(update={"pieces": [p.model_copy(update={"material": wish.plastic}) if p.make == "print" else p for p in t.pieces]})


# Where a thing goes and what it is for. "A knob for my oven" is no oven.
ASIDE = re.compile(
    r"\b(?:for|on|in|under|above|next to|behind|beside|into|onto|to hold|that holds?|holding)(?: (?:my|the|a|an|our|your|her|his|all))*"
    r"(?: \d[\d.,]* ?(?:kg|g|lbs?|mm|cm|m|inch|l)\b)?"
    r"(?: (?!(?:that|which|when|with|and|if|to|for|on|in|so)\b)[a-z][\w'-]*){1,3}"
)
UNIT = r"(?:mm|cm|m|in|inch|inches|kg|g|lbs?|l|liters?|ft|feet|foot|x|by|deg\w*)\b"
FEW = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "eight": 8, "ten": 10, "twelve": 12}
PRINTER = rf"(?:printer|print(?:ing)? bed|build (?:plate|volume))[^.;\d]{{0,30}}{NUM} ?(?:x|×|by) ?{NUM}(?: ?(?:x|×|by) ?{NUM})?(?: ?mm)?"
WEATHER = (
    r"\bpetg\b|\boutdoors?\b|(?<!mm )(?<!cm )\boutside\b|\bgarden\b|\bbalcony\b|\bterrace\b|\bshower\b|\bbath(?:room)?\b|\bdishwasher\b|"
    r"\b(?:in|for) (?:my |the |a )?(?:car|van)\b"
)


def plain(t: str) -> str:
    """1 1/2 and 3/4 as decimals, two and three as digits."""
    t = re.sub(rf"\b(?:{'|'.join(FEW)})\b", lambda m: str(FEW[m[0]]), t)
    return re.sub(r"(?:(\d+)[ -])?(\d)/(2|4|8|16)(?=\D)", lambda m: f"{int(m[1] or 0) + int(m[2]) / int(m[3]):g}", t)


def pick(t: str) -> tuple[Ready, re.Match[str]] | None:
    """The thing a goal asks for: the one named first. `t` is in small letters."""
    found = []
    for r in all_ready().values():
        for m in re.finditer(r.words, t):
            if re.search(r"\b(?:for|on|in|under|above|at|to|into|onto|from) (?:my |the |a |an |our |your )?(?:[a-z]+ )?$", t[: m.start()]):
                continue  # it goes there, or is for it
            if re.search(r"\bwith (?:(?:\d+|a|an|the|some|two|three) )?(?:[a-z]+ )?$", t[: m.start()]):
                continue  # it is on something else
            found.append((m.start(), -len(m[0]), r.id, r, m))
            break
    return min(found, key=lambda x: x[:3])[3:] if found else None


def rest(r: Ready, t: str) -> str:
    """The goal without where the thing goes, what it is for and words that belong to it."""
    for rx in (*([r.ignore] if r.ignore else []), ASIDE, PRINTER):
        t = re.sub(rx, " ; ", t)
    return t


def read(r: Ready, t: str, at: int = 0) -> tuple[Wish, int, list[str], list[str]]:
    """Its sizes from the text, how many, what we have to say about them, and the expressions that were used."""
    own: dict[str, float] = {}
    said: list[str] = []
    used: list[str] = [r.words] + ([r.ignore] if r.ignore else [])
    left, bed, many = t, None, 1
    sizes = {s.id: s for s in r.thing.sizes if not s.result}
    if m := re.search(PRINTER, left):
        x, y, z = (float((v or m[1]).replace(",", ".")) for v in (m[1], m[2], m[3]))
        bed = tuple(min(2000.0, max(50.0, v)) for v in (x, y, z))
        left = left.replace(m[0], " ")
        used.append(re.escape(m[0]))
    for rx, answer in r.tell:
        if re.search(rx, left):
            said.append(answer)
            left = re.sub(rx, " ", left)
            used.append(rx)
    meant: dict[str, float] = {}  # "for 8 people". A number the user gives counts more
    because: list[tuple[set[str], str]] = []
    for rx, set_, why in r.usual:
        if (m := re.search(rx, t)) and not set(set_) & set(meant):
            n = float(m[1]) if m.groups() and m[1] else 1.0
            meant |= {k: value(v, {"N": n}) for k, v in set_.items()}
            many = round(meant.pop("many", many))
            because.append((set(set_), why.format(n=f"{n:g}")))
            left = left.replace(m[0], " ", 1)
            used.append(re.escape(m[0].strip()))
    prints = any(p.make == "print" for p in r.thing.pieces)
    plastic = "petg" if prints and (m := re.search(WEATHER, t)) else "pla" if prints and re.search(r"\bpla\b", t) else None
    if plastic == "petg" and any(p.material != "petg" for p in r.thing.pieces if p.make == "print"):
        said.append("It is printed in PETG, because PLA goes soft in the sun and in warm water.")
    used += [r"\bpetg\b", r"\bpla\b", r"3-?d[- ]?print\w*|\bprint(?:ed|able)?\b", r"\bwood(?:en)?\b|\bplywood\b|\bpine\b"]

    def take(s: Size, number: str, unit: str | None, text: str) -> None:
        nonlocal left
        v = float(number.replace(",", "."))
        table = UNITS.get(s.unit, ("", {}))[1]
        v *= table.get((unit or "").strip(), 1)
        own[s.id] = v  # also when it is more than the drawing can do. Then the checks say so
        left = left.replace(text, " ", 1)
        used.extend((re.escape(text), rf"\b(?:{s.say})\w*" if s.say else "(?!)"))

    if r.xyz and (m := re.search(rf"{NUM} ?{LEN}? ?(?:x|×|by|\*) ?{NUM} ?{LEN}?(?: ?(?:x|×|by|\*) ?{NUM} ?{LEN}?)?", left)):
        last = m[6] or m[4] or m[2] or "mm"
        for id, (n, u) in zip(r.xyz, ((m[1], m[2]), (m[3], m[4]), (m[5], m[6])), strict=True):
            if n:
                take(sizes[id], n, u or last, "\0")
        left = left.replace(m[0], " ", 1)
        used.append(re.escape(m[0].strip()))
    for s in sizes.values():
        if s.turn_on and (m := re.search(s.turn_on, left)):
            own[s.id] = 1
            used.append(re.escape(m[0]))
        if s.id in own or not s.say:
            continue
        unit = UNITS.get(s.unit, ("", {}))[0]
        u = unit if unit else "()"
        if s.unit:
            bare = "?" if s.unit == "mm" else ""  # "720 high", but not "5 holds"
            rx = [rf"{NUM} ?-?{u}{bare}(?: (?:in|of))? ?-?(?:{s.say})",
                  rf"(?:{s.say})\w*(?: (?:is|of|up|to|at|least|about|with|from|a|the)\b)*:? ?{NUM}(?: ?{u}{'|(?=[,.;]| and| with| ?$)' if bare else ''})"]
        else:
            rx = [rf"{NUM}() ?-?(?:[a-z]+ )?(?:{s.say})"]
        for one in rx:
            if m := re.search(one, left):
                take(s, m[1], m[2], m[0])
                break
    for kind in ("in", "mm", "kg", "°", "mAh", "h"):  # a number on its own belongs to the first size it can mean
        free = [s for s in sizes.values() if s.unit == kind and s.id not in own and s.say]
        for s in free:
            if m := re.search(rf"{NUM} ?-?{UNITS[kind][0]}", left):
                take(s, m[1], m[2], m[0])
    said += [why for of, why in because if of - set(own)]
    own = {k: v for k, v in meant.items() if k not in own} | own
    if many == 1 and (m := re.search(r"\b(?:set of (\d{1,3})|(\d{1,3}) (?:pieces|pcs|copies|of them)|(?:x|times) ?(\d{1,3})$)(?! ?(?:mm|cm|x))", left.strip())):
        many = int(m[1] or m[2] or m[3])
        used.append(re.escape(m[0]))
    before = t[:at]
    if (m := re.search(rf"(?<![\d.,])\b(\d{{1,3}}) (?:(?!{UNIT})[a-z-]+ ){{0,2}}$", before)) and "n" not in own:
        many = int(m[1])
        used.append(rf"\b{m[1]}\b")
    if not own:
        said.append("You gave no sizes, so these are common ones. You can change them.")
    return Wish(ready=r.id, own=own, plastic=plastic, **({"printer_mm": bed} if bed else {})), min(500, max(1, many)), said, used
