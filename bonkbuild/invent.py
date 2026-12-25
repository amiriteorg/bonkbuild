"""Things nobody has drawn yet. A language model draws them in the language of things/model.py, with parts from the library, and code judges it.

What the model writes is never taken as true: weights, prices and links of bought parts come from the library, everything else is worked out from
the shapes, and what is wrong goes back to it. If it still fails after that, the page says so, like for any other thing.
"""

from __future__ import annotations

import json
import re
import time
from math import cos, radians
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from . import doing, proof
from .library import Item, get
from .library.find import fits, kinds, rated
from .library.item import amounts
from .library.scout import scout
from .schemas import RequirementsSpec
from .study import numbers, pins, study, together
from .things import kernel, ready
from .things.build import _limits
from .things.circuit import BOARDS, look, pins_h
from .things.judge import METAL, STUFF, Work, heard, work, yours
from .things.model import (
    Aim,
    Air,
    Ask,
    Buy,
    Circuit,
    Concept,
    Goal,
    Ground,
    Heat,
    Join,
    Load,
    Move,
    Open,
    Piece,
    Program,
    Size,
    Source,
    Stage,
    Thing,
    Water,
    Wish,
)
from .things.sums import names, value

TRIES = 5
ENOUGH = 1200  # seconds. After that a drawing that isn't perfect is better than another try


class Need(BaseModel):
    search: str = Field(max_length=120)
    why: str = Field("", max_length=300)


class Topic(BaseModel):
    """Something that decides whether a thing of this kind is any good, although nobody asked for it."""

    what: str = Field(min_length=3, max_length=60)
    means: str = Field(max_length=300)
    question: str = Field(max_length=300)


class Shopping(BaseModel):
    asks: list[Ask] = Field([], max_length=24, description="only id, words and means")
    topics: list[Topic] = Field([], max_length=8)
    questions: list[str] = Field([], max_length=9)
    papers: list[str] = Field([], max_length=5)
    parts: list[Need] = Field([], max_length=14)
    circuit: bool = False
    program: bool = False
    floats: bool = False
    flies: bool = False
    drives: bool = False
    aim: str = Field("", max_length=200)
    cant: str = Field("", max_length=300)


class Refused(ValueError):
    """It shouldn't be built from this."""


TINY = {"resistor", "capacitor", "inductor", "diode", "transistor", "fuse", "crystal", "chip", "mcu", "led", "cable"}  # nobody has to see where they are
ON_BOARD = TINY | {"sensor", "connector", "switch", "sound"}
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
        if p.make == "saw" and (i := get(p.part) if p.part else None) and i.kind == "profile":
            url = i.url if i.url.startswith("https://") else None
            meter = round(i.usd * 1000 / i.size_mm[0], 2) if i.usd is not None and i.size_mm else None
            out.append(p.model_copy(update={"url": url, "usd": meter, "note": _note(p.note, f"{re.sub(r', [0-9.]+ m$', '', i.name)}.")}))
            continue
        if p.make not in ("buy", "board"):
            if p.make == "saw" and p.part:
                bad.append(f"`{p.part}` isn't a tube, bar or section in the parts list. Copy an id exactly, or leave `part` out.")
            out.append(p.model_copy(update={"part": None, "url": None} | ({"usd": None} if p.make == "saw" else {})))
            continue
        i = get(p.part) if p.part else None
        if p.part and not i:
            bad.append(f"`{p.part}` isn't an id of the parts list. Copy one exactly, or leave `part` out.")
        flies = {r.piece for r in (thing.air.rotors if thing.air else [])}
        if i and i.kind == "propeller" and i.specs.get("For") != "water" and thing.water and p.id not in flies:
            bad.append(f"`{p.id}` turns under water, but {i.name} is made for air. Take a propeller for boats with a bore that fits its shaft, and leave "
                       "`part` out if the list has none.")  # fmt: skip
            i = None
        if not i:
            say = "Its numbers are an estimate, so check them against the data sheet of what you buy." if p.make == "buy" else ""
            out.append(p.model_copy(update={"part": None, "url": None, "note": _note(p.note, after=say)}))
            continue
        guess = [w for w, v in (("size", i.size_mm), ("weight", i.grams), ("price", i.usd)) if v is None]
        say = f"The {' and '.join(guess)} {'is' if len(guess) == 1 else 'are'} an estimate." if guess else ""
        out.append(p.model_copy(update={
            "url": i.url if i.url.startswith("https://") else None, "note": _note(p.note, f"{i.name}.", say),
            "grams": i.grams if i.grams is not None else p.grams, "usd": i.usd if i.usd is not None else p.usd,
            "wet_grams": next((g for what, g, _ in amounts(i.specs.get("Weight in water", "")) if what == "g"), p.wet_grams),
            "rated": next((g / 1000 for what, g, _ in amounts(i.specs.get("Depth rating", "")) if what == "mm"), p.rated),
        }))  # fmt: skip
    parts = {p.id: get(p.part) for p in out if p.part}
    if air := thing.air:
        rotors = [r.model_copy(update=_sheet(parts.get(r.piece), parts.get(r.motor or ""))) for r in air.rotors]
        air = air.model_copy(update={"rotors": rotors})
    if ground := thing.ground:
        wheels = []
        for w in ground.wheels:
            try:
                volts = value(w.volts, thing.numbers()) if w.volts is not None else None
            except ValueError:  # a sum that doesn't work out. `wrong` says so
                volts = None
            sheet, motor = _geared(parts.get(w.motor or ""), volts), parts.get(w.motor or "")
            wheels.append(w.model_copy(update=sheet))
            if sheet and volts > 1.3 * (most := max(float(v) for k in motor.specs for v in re.findall(r"([\d.]+) ?V(?:DC)?\b", k))):
                bad.append(f"`{w.motor}` is a motor for {most:g} V and gets {volts:g} V. It burns out. Take one for that voltage, or a lower voltage.")
        ground = ground.model_copy(update={"wheels": wheels})
    return thing.model_copy(update={"pieces": out, "air": air, "ground": ground}), bad


MOTOR = {"kv": r"^(?:motor )?kv\b", "ohm": r"(?:phase|internal) resistance", "idle": r"^(?:.dle|no.load) current", "amps": r"^(?:peak|max).*(?:current|amps)"}


def _sheet(prop: Item | None, motor: Item | None) -> dict[str, float]:
    """What the data sheets say about a propeller and its motor, for the sums of `air`."""
    out = {}
    for name, rx in (("d", "^diameter"), ("pitch", "^pitch")):
        v = next((v for k, v in prop.specs.items() if re.match(rx, k, re.I)), "") if prop and prop.kind == "propeller" else ""
        if m := re.match(r"([\d.]+) ?(in|mm)\b", v):
            out[name] = round(float(m[1]) * (25.4 if m[2] == "in" else 1), 1)
    if prop and (m := re.match(r"([2-6])\b", prop.specs.get("Blades", ""))):
        out["blades"] = float(m[1])
    for name, rx in MOTOR.items() if motor and motor.kind == "bldc" else ():
        v = next((v for k, v in motor.specs.items() if re.search(rx, k, re.I)), "")
        if m := re.match(r"[^\d]{0,2}(\d+(?:\.\d+)?)(?: ?[±-] ?[\d.]+)? ?(mΩ|Ω|A|KV)?", v):
            out[name] = float(m[1]) / (1000 if m[2] == "mΩ" else 1)
    return {k: v for k, v in out.items() if v > 0 and not (k == "ohm" and v > 20)}


def _geared(motor: Item | None, volts: float | None) -> dict[str, float]:
    """What the data sheet says about a motor with a shaft, for the sums of `ground`. At other volts all of it goes up or down with them."""
    if not motor or motor.kind not in ("gearmotor", "motor") or not volts:
        return {}
    said: dict[str, list[tuple[float, float]]] = {}  # name: (volts, value)
    for k, v in motor.specs.items():
        free, stop = re.search(r"no.?load", k, re.I), re.search(r"stall", k, re.I)
        name = ("rpm" if re.search("speed", k, re.I) else "idle" if re.search("current", k, re.I) else "") if free else (
            ("nm" if re.search("torque", k, re.I) else "amps" if re.search("current", k, re.I) else "") if stop else "")  # fmt: skip
        what = {"rpm": "rpm", "nm": "Nm", "idle": "A", "amps": "A"}.get(name)
        at = re.search(r"([\d.]+) ?V", k)
        got = next((x for u, x, _ in amounts(v) if u == what and x > 0), None) if at else None
        if got and at and not re.search(r"theor", k, re.I):
            said.setdefault(name, []).append((float(at[1]), got))
    out = {}
    for name, all_ in said.items():
        own, x = min(all_, key=lambda p: abs(p[0] - volts))
        out[name] = float(f"{x * (1 if name == 'idle' else volts / own):.4g}")
    return out if "rpm" in out and "nm" in out else {}


GUESSED = re.compile(r"\s*(?:Its numbers are an estimate, so check them against the data sheet of what you buy|"
                     r"The (?:(?:size|weight|price)(?: and )?)+ (?:is|are) an estimate)\.")  # fmt: skip


def _note(note: str, name: str = "", after: str = "") -> str:
    """The note with what code adds around it, once, however often a drawing comes through here."""
    note = GUESSED.sub("", note)
    note = note.replace(name, "") if name else note
    return " ".join(t for t in (name, " ".join(note.split()), after) if t)[:400]


def _metal(i: Item, material: str) -> float:
    """mm² that the section of a listed tube or bar is made of, when the list knows it. Otherwise 0."""
    if said := re.search(r"^(\d+) mm²", i.specs.get("Steel in the section", "")):
        return float(said[1])
    return i.grams / i.size_mm[0] / STUFF[material].density if i.grams and i.size_mm else 0.0


def _made_of(i: Item, material: str) -> str:
    """The other material that the list says it is made of."""
    says = f"{i.name} {i.specs.get('Material', '')}".lower()
    has = [k for k, rx in (("steel", r"steel"), ("aluminium", r"alumini?um|en aw"), ("carbon", r"carbon fib")) if re.search(rx, says)]
    return has[0] if has and material not in has else ""


def wrong(thing: Thing, wish: Wish, first: bool = True, spec: RequirementsSpec | None = None) -> list[str]:
    """What has to be better, in words that help to redraw it."""
    try:
        w = work(wish)
    except (ValueError, ValidationError) as e:
        return [f"It can't be drawn: {e}."]
    out = []
    for m in w.made:
        i = get(m.piece.part) if m.piece.part else None
        if i and m.piece.make == "saw" and (other := _made_of(i, m.piece.material)):
            out.append(f"`{m.piece.id}` is drawn of {m.piece.material}, but {i.name} is made of {other}.")
        elif i and m.piece.make == "saw" and i.size_mm:
            drawn, real = kernel.volume(m.mesh)[0] / max(m.size), _metal(i, m.piece.material)
            if not _fits(sorted(m.size)[:2], sorted(i.size_mm)[:2]) or real and not 0.6 < drawn / real < 1.15:
                have, want = (" × ".join(f"{v:.0f}" for v in sorted(s)[:2]) for s in (m.size, i.size_mm))
                out.append(f"`{m.piece.id}` is drawn {have} mm with {drawn:.0f} mm² of material in its section, but {i.name} is {want} mm"
                           + (f" with {real:.0f} mm². Draw it hollow, with its wall." if real else "."))
        elif i and i.size_mm and not _fits(sorted(m.size), sorted(i.size_mm)):
            have, want = (" × ".join(f"{v:.0f}" for v in s) for s in (m.size, i.size_mm))
            out.append(f"`{m.piece.id}` is drawn {have} mm, but {i.name} is {want} mm.")
        if m.piece.make in ("buy", "board") and (m.piece.grams is None or m.piece.usd is None):
            out.append(f"`{m.piece.id}` needs `grams` and `usd`, because the list doesn't have them. Estimate them.")
    for c in [*(_limits(spec, w) if spec else []), *w.checks]:
        if c.status == "FAIL":
            more = " If no honest design reaches this, leave the goal as it is and say so in its `why`." if c.id.startswith("goal_") else ""
            if more and not yours(thing, g := thing.goals[int(c.id[5:])]) and not g.source:
                more = (" The user didn't name that number. If it is only what you aim for, give the goal `target: true` and say in its `why` what is reached. "
                        "If a part, a fact or physics sets it, change the design.")  # fmt: skip
            out.append(f"{c.label}: {c.detail}{more}")
        elif first and c.status == "WARN" and c.id in WORTH:
            out.append(f"{c.label}: {c.detail}")
        elif first and c.id == "joins":
            out.append(f"{c.label}: {c.detail} Put the joints into `joins`.")
    out += untrue(thing, w) + (leans(thing, w) if first else [])
    if thing.new and not (thing.open and thing.plan):
        out.append("It is `new`, so `open` and `plan` can't be empty.")
    if not thing.goals and not thing.loads and first:
        out.append("It has no `goals` and no `loads`. Turn what the user asked for into sums that can be checked, or say in `about` why nothing can.")
    return out


SAID = re.compile(r"\bthe user(?:'s)?\b|\byou (?:asked|gave|want|wanted|named|said)\b|\byour(?= \d)", re.I)


def _never_said(thing: Thing) -> list[str]:
    """Numbers that a text puts in the user's mouth. In three drawings out of three they came from what an expert had added."""
    if not (mine := " ".join(a.words for a in thing.asks if not a.expert)):
        return []
    texts = [(f"Size `{s.id}`", s.why) for s in thing.sizes] + [(f"Goal `{g.label}`", g.why) for g in thing.goals]
    texts += [(f"Request `{a.id}`", a.how) for a in thing.asks] + [(f"`{p.id}`", p.note) for p in thing.pieces] + [("`about`", thing.about)]
    names = [name for name, text in texts for s in re.split(r"(?<=[.;!?])\s", text)
             if SAID.search(s) and (n := re.findall(r"\d+(?:\.\d+)?", re.sub(r"\bf\d+\b", "", s))) and not any(heard(mine, float(x)) for x in n)]  # fmt: skip
    if not names:
        return []
    return [f"{', '.join(dict.fromkeys(names))}: says that the user gave a number, but the user only said: {mine}. The rest is what an expert added or "
            "what you chose. Say it is our own figure, and where it comes from."]


SHEER = 40  # times as long as it is thick


def leans(thing: Thing, w: Work) -> list[str]:
    """Upright metal plates that nothing pushes sideways. A rack held bikes up between two such plates, and was only checked
    for a bike that falls on its rail."""
    pushed = {q.piece for q in thing.loads if q.aside}
    out = []
    for m in w.made:
        p, size = m.piece, sorted(m.size)
        if p.make != "cut" or p.material not in METAL or p.id in pushed or p.apart or size[2] < SHEER * size[0]:
            continue
        rx, ry = (radians(v) for v in m.placed[0][1][3:5])
        if abs(cos(rx) * cos(ry)) < 0.5:  # its thin side doesn't point up
            out.append(f"`{p.id}` ({size[0]:g} mm thick, {size[2]:.0f} mm long)")
    if not out:
        return []
    return [f"Upright plates that nothing checks for a push sideways: {', '.join(out)}. Whatever leans on one bends it. Give it a load with `aside: true`, "
            "`held` where it is fixed and `pulls` where something leans on it. If it bends too far, fold it, brace it or hold both ends."]


RIGHTS = re.compile(r"\brights? itself|\bself-?\s?right|\b(?:comes?|rolls?) back up(?:right)?\b", re.I)
DOUBT = re.compile(r"\b(?:not|never|no|whether|open|unless|cannot|without)\b|n't\b", re.I)


def untrue(thing: Thing, w: Work) -> list[str]:
    """What the drawing's own words claim, where code worked out something else."""
    out = []
    says = [(f"Goal `{g.label}`", g.label, g.why) for g in thing.goals] + [(f"Request `{a.id}`", a.words, a.how) for a in thing.asks]
    if thing.water and w.totals.get("back", 180) < 180:
        for name, _, text in [*says, ("`about`", "", thing.about)]:
            if any(RIGHTS.search(s) and not DOUBT.search(s) for s in re.split(r"(?<=[.;!?])\s", text)):
                out.append(f"{name} says that it rights itself, but tipped to {w.totals['back']:.0f}° it doesn't come back. Say how it is, or change the hull.")
    if thing.heat and "warm" in w.totals:
        watts = value(thing.heat.watts, w.numbers)
        for name, about, text in says:
            said = [float(n) for n in re.findall(r"(\d+(?:\.\d+)?) ?W\b(?! ?/)", text)] if re.search(r"\b(?:heat|warm)", about, re.I) else []
            if said and not any(abs(n - watts) <= 0.06 * watts for n in said):
                out.append(f"{name} counts with {said[0]:g} W of heat, but `heat` has {watts:g} W. Use the number that is right in both places.")
    out += _never_said(thing)
    known = [*w.numbers.values(), *(x for m in w.made for x in m.size)]
    for name, _, text in [("`about`", "", thing.about), *((f"Request `{a.id}`", "", a.how) for a in thing.asks)]:
        for n, what in re.findall(r"\b(\d+(?:\.\d+)?) mm ([a-z]{4,})", text):  # "six 180 mm wheels", drawn with 200 mm
            size = next((s for s in thing.sizes if s.unit == "mm" and not s.hide and s.label.lower().startswith(what.removesuffix("s"))), None)
            if size and not any(abs(float(n) - x) <= 0.01 * x + 0.05 for x in known):
                out.append(f"{name} says {n} mm {what}, and nothing in the drawing has that size. {size.label} is {w.numbers[size.id]:g} mm. Say how it is.")
    return out


WORTH = {"loose", "thin", "stands", "floats", "upright", "level", "speed", "wet", "lifts", "balance", "climbs", "clearance", "drives", "pulls", "slope",
         "turns", "steers", "warm", "soft"}  # warnings that are worth one more round  # fmt: skip


def _fits(drawn: list[float], real: list[float]) -> bool:
    return all(d >= r * 0.93 - 0.5 and d <= r * 1.2 + 3 for d, r in zip(drawn, real, strict=True))


def examples() -> str:
    return "\n\n".join(json.dumps(ready.get(id).thing.model_dump(mode="json", exclude_defaults=True), ensure_ascii=False) for id in ("phone", "wall_shelf"))


# ------------------------------------------------------------------------------------------- what was asked


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9.,]+", " ", s.lower()).strip(" .,")


BEST = re.compile(r"\bas \w+ as (?:possible|it gets|you can)\b|\b(?:smallest|lightest|cheapest|longest|quietest|fastest)\b", re.I)


def asked(goal: str, asks: list[Ask]) -> list[Ask]:
    """The user's requests. What the model made up is dropped, and every number it left out is put back with the words around it."""
    said = _squash(goal)
    out = [a for a in asks if a.words and _squash(a.words) in said]
    have = " ".join(_squash(a.words) for a in out)
    for part in re.split(r"[;\n]|,\s|\.\s|\.$|\band\b|\bthat\b|\bwith\b", goal):
        for n in re.findall(r"\d+(?:[.,]\d+)?", part):
            if not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d.])", have) and _squash(part):
                out.append(Ask(id="a0", words=part.strip()[:300]))
                have += " " + _squash(part)
    return [a.model_copy(update={"id": f"a{i}", "by": "", "how": "", "unmet": False}) for i, a in enumerate(out[:24], 1)]


def expected(topics: list[Topic]) -> list[Ask]:
    """What somebody who knows such things would look at. It is answered like a request, but shown apart from the user's own words."""
    return [Ask(id=f"e{i}", words=t.what, means=t.means, expert=True) for i, t in enumerate(topics, 1)]


def reasoned(thing: Thing, facts: list[Source]) -> list[str]:
    """Why it is built like this: at least two ways, and what decided."""
    if not (c := thing.concept):
        return ["`concept` is missing. Weigh up at least two ways to build it that really differ, choose one and say what decided it."]
    out = []
    if c.chosen.lower() not in {o.name.lower() for o in c.options}:
        out.append(f"`concept.chosen` is \"{c.chosen}\", which is none of its `options`.")
    if gone := set(c.sources) - {f.id for f in facts}:
        out.append(f"`concept` names facts that don't exist: {', '.join(sorted(gone))}.")
    if facts and not c.sources:
        out.append("`concept` names no fact in `sources`. Decide it from what was looked up.")
    return out


def answered(thing: Thing, asks: list[Ask], circuit: Circuit | None, first: bool = True) -> tuple[Thing, list[str]]:
    """The requests in the user's words, each with what the drawing says answers it. Also says which have no answer."""
    got, out, bad = {a.id: a for a in thing.asks}, [], []
    things = {x.id for x in [*thing.sizes, *thing.pieces, *(circuit.devices if circuit else [])]}
    goals = {g.label.lower() for g in [*thing.goals, *thing.moves]}
    for a in asks:
        x = got.get(a.id)
        if BEST.search(a.words) and not re.search(r"\d", a.words):  # nothing meets or misses that. It is what the sizes are improved for
            out.append(a.model_copy(update={"by": "aim", "how": x.how if x else ""}))
            if not thing.aim:
                bad.append(f"Request `{a.id}`, \"{a.words}\", is what `aim` is for. Fill it in.")
            continue
        if not x or not (x.by or x.unmet or x.code):
            out.append(a)
            bad.append(f"Request `{a.id}`, \"{a.words}\", has no answer in `asks`.")
            continue
        out.append(a.model_copy(update={"by": x.by, "how": x.how, "unmet": x.unmet, "code": x.code}))
        if x.unmet or x.code and not x.by:
            continue
        if x.by.lower() not in goals and x.by not in things and x.by != "open":
            bad.append(f"Request `{a.id}`: `{x.by}` isn't the label of a goal or a move, or the id of a size, a piece or a device.")
        elif first and re.search(r"\d", a.words) and x.by in {p.id for p in thing.pieces if p.make in ("print", "cut", "saw")}:
            bad.append(f"Request `{a.id}`, \"{a.words}\", has a number. Answer it with a goal that works it out, not with a piece.")
    return thing.model_copy(update={"asks": out}), bad


def cited(thing: Thing, facts: list[Source]) -> tuple[Thing, list[str]]:
    """The facts go into the drawing as they were found. A size that names one has to have its number."""
    by, bad = {f.id: f for f in facts}, []
    for s in [*thing.sizes, *thing.goals]:
        if s.source and s.source not in by:
            bad.append(f"There is no fact `{s.source}`. Leave `source` out where no fact is behind it.")
        elif s.source and isinstance(s, Size) and isinstance(s.value, (int, float)) and s.value:
            said = [float(n) for n in numbers(by[s.source].quote)]
            if not any(abs(s.value - n * k) <= abs(s.value) * 0.02 for n in said for k in (1, 10, 100, 1000, 0.1, 0.01, 0.001, 25.4, 304.8)):
                bad.append(f"`{s.id}` is {s.value:g} and names `{s.source}`, but that says: {by[s.source].quote}")
    return thing.model_copy(update={"sources": facts}), bad


def placed(thing: Thing, c: Circuit | None) -> list[str]:
    """Every part of the circuit that takes room has to be in the drawing."""
    if not c:
        return []
    ids, parts, board = {p.id for p in thing.pieces}, {p.part for p in thing.pieces if p.part}, any(p.make == "board" for p in thing.pieces)
    out = []
    for d in c.devices:
        if d.id in ids or d.part and d.part in parts:
            continue
        i = get(d.part) if d.part else None
        if not (i.kind in (ON_BOARD if board else TINY) if i else d.value or len(d.pins) <= 2):
            out.append(d.label + f" (`{d.id}`)")
    return [f"The circuit has {', '.join(out[:6])}. Draw {'them' if len(out) > 1 else 'it'}, with the same `part` or the same `id`."] if out else []


# ----------------------------------------------------------------------------------------------- the steps


def shop(goal: str, model: Any) -> Shopping:
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agents import Unusable, _agent

    try:
        return _agent("shop", Shopping, model).run_sync(f"The goal:\n{goal}").output
    except UnexpectedModelBehavior as e:
        raise Unusable("It didn't send a plan we can use. Try again, or say it in other words.") from e


def _told(goal: str, asks: list[Ask], facts: list[Source]) -> str:
    out = [f"The goal:\n{goal}"]
    for title, expert in (("What was asked for", False), ("What decides whether such a thing is any good", True)):
        if some := [a for a in asks if a.expert == expert]:
            out.append(f"{title}:\n" + "\n".join(f'- `{a.id}`: "{a.words}"' + (f" ({a.means})" if a.means else "") for a in some))
    if facts:
        out.append("What was looked up. Code found every quote on its page:\n" + "\n".join(f'- `{f.id}`: {f.says} "{f.quote}" {f.url}' for f in facts))
    return "\n\n".join(out)


NO_MOTOR = re.compile(r"servo|driver|esc\b|control", re.I)
FLOWN = re.compile(r"flight controller|autopilot|pixhawk|ardupilot|betaflight|\binav\b", re.I)


def unflown(c: Circuit) -> str:
    """What hangs on three or more propellers falls when its program has a mistake, so that program has to be one that has flown for years."""
    kind = lambda d: i.kind if d.part and (i := get(d.part)) else ""  # noqa: E731
    motors = [d for d in c.devices if kind(d) == "bldc" or re.search(r"\bmotor\b", d.label, re.I) and not NO_MOTOR.search(d.label)]
    if len(motors) < 3 or any(d.id != c.controller and (kind(d) == "flight" or FLOWN.search(d.label)) for d in c.devices):
        return ""
    return ("It hovers on its motors, so it needs a flight controller that is sold ready-made and runs Betaflight, INAV or ArduPilot. Take one that knows this "
            "layout, connect gyro, receiver, motors and servos the way its maker shows, and leave `controller` and `board` out.")  # fmt: skip


def wire(told: str, parts: str, facts: list[Source], model: Any, program: bool = False, flies: bool = False) -> Circuit | None:
    """The circuit, as good as it gets. None when nothing usable came back."""
    from pydantic_ai import ModelRetry, RunContext
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agents import _agent
    from .models import online

    best: list[tuple[int, Circuit]] = []
    boards = "\n".join(f"- `{id}`: {name}, {chip.volts:g} V signals" for id, (name, chip, _) in BOARDS.items())
    agent = _agent("circuit", Circuit, model, boards, retries=TRIES)
    known = {f.id for f in facts}

    @agent.output_validator
    def check(ctx: RunContext[None], c: Circuit) -> Circuit:
        bad = [f"`{d.part}` isn't an id of the parts list. Copy one exactly, or leave `part` out." for d in c.devices if d.part and not get(d.part)]
        bad += [f"There is no fact `{d.source}`." for d in c.devices if d.source and d.source not in known]
        bad += look(c).wrong
        if flies and (no := unflown(c)):
            bad.append(no)
        if program and not flies and not (c.controller and c.board in BOARDS) and ctx.retry < 2:
            bad.append("It needs a program, so it needs a `controller` and a `board` from the list. The program is then written and compiled for it.")
        if not bad and ctx.retry < 2 and online(model):
            bad += pins(c, facts)
        best.append((len(bad), c))
        if bad and ctx.retry < ctx.max_retries:
            doing.say(f"Correcting the circuit: {len(bad)} mistake{'s' * (len(bad) > 1)} found")
            raise ModelRetry("The checks found this. Correct it and send the whole circuit again:\n" + "\n".join(f"- {b}" for b in bad[:12]))
        return min(best, key=lambda x: x[0])[1]

    try:
        c = agent.run_sync(f"{told}\n\nParts from the list:\n\n{parts}").output
    except UnexpectedModelBehavior:
        c = min(best, key=lambda x: x[0])[1] if best else None
    if c:  # nothing may point to a part or a fact that doesn't exist
        fix = [d.model_copy(update={"part": d.part if d.part and get(d.part) else None, "source": d.source if d.source in known else None}) for d in c.devices]
        c = c.model_copy(update={"devices": fix})
    return c


def code(told: str, c: Circuit, model: Any) -> Program | None:
    """The program for the controller. It counts as compiled only when it was, on this computer."""
    from pydantic_ai import ModelRetry, RunContext

    from . import program
    from .agents import _agent

    last: list[Program] = []
    agent = _agent("program", Program, model, retries=TRIES)

    @agent.output_validator
    def check(ctx: RunContext[None], p: Program) -> Program:
        if not (bad := program.wrong(c, p)):
            try:
                ok, said = program.compiled(c, p)
                if ok:
                    proof.put("program", program.files(c, p), said)
                else:
                    bad = [f"It doesn't compile for the {program.board_name(c)}:\n{said}"]
            except RuntimeError:  # no compiler here, or no internet. The page then says that nobody compiled it
                pass
        last.append(p)
        if bad and ctx.retry < ctx.max_retries:
            raise ModelRetry("Correct this and send the whole program again:\n" + "\n".join(f"- {b}" for b in bad[:10]))
        return p

    try:
        return agent.run_sync(f"{told}\n\nThe circuit:\n{c.model_dump_json(exclude_defaults=True)}\n\npins.h:\n{pins_h(c)}").output
    except doing.Stopped:
        raise
    except RuntimeError:  # without a program the design still says what has to be built
        return last[-1] if last else None


def draw(goal: str, wish: Wish, model: Any = None, spec: RequirementsSpec | None = None) -> Wish:
    """The wish with a drawing in it. Raises Refused when it shouldn't be built, RuntimeError when no usable drawing came back."""
    doing.say("Reading your brief closely")
    brief = shop(goal, model)
    if brief.cant:
        raise Refused(brief.cant)
    asks, missing = [*asked(goal, brief.asks), *expected(brief.topics)], lacking(brief.parts)
    questions = [*(t.question for t in brief.topics), *brief.questions]
    what = [f"{len(questions)} questions"] * bool(questions) + [f"{len(missing)} parts our list doesn't have"] * bool(missing)
    if what:
        doing.say(f"Looking up {' and '.join(what)} on the web{' and in research papers' if brief.papers else ''}")
    found, facts = together([lambda: scout(missing, model) if missing else [], lambda: study(goal, questions, model, None, brief.papers)])
    told, parts = _told(goal, asks, facts), offer(brief.parts, found) or "Nothing has to be bought."
    circuit = None
    if brief.circuit:
        doing.say(f"Designing the circuit, from {len(facts)} facts that were looked up" if facts else "Designing the circuit")
        circuit = wire(told, parts, facts, model, brief.program, brief.flies)
    jobs = [lambda: _draw(told, wish, parts, asks, facts, circuit, brief, model, spec)]
    if circuit and circuit.controller and circuit.board in BOARDS and not look(circuit).wrong:
        jobs.append(lambda: code(told, circuit, model))
    doing.say("Drawing it, piece by piece" + (", and writing its program" if len(jobs) > 1 else ""))
    thing, *more = together(jobs)
    thing = thing.model_copy(update={"circuit": circuit, "program": more[0] if more else None, "sources": _used(thing, circuit, facts), "tuned": None})
    return wish.model_copy(update={"drawn": thing, "ready": None, "own": {}})


class Change(BaseModel):
    """What the user wants different in a drawing that is finished."""

    asks: list[Ask] = Field([], max_length=12, description="only id, words and means")
    replaced: list[str] = Field([], max_length=24)
    parts: list[Need] = Field([], max_length=8)
    questions: list[str] = Field([], max_length=5)
    papers: list[str] = Field([], max_length=3)
    circuit: bool = False
    program: bool = False
    cant: str = Field("", max_length=300)


def settled(wish: Wish) -> Thing:
    """The drawing with the sizes the user set in it. Those were chosen, so no search for better ones touches them."""
    t = ready.thing_of(wish)
    return t.model_copy(update={"tuned": None, "sizes": [s.model_copy(update={"value": wish.own[s.id], "tune": False}) if s.id in wish.own and not s.result
                                                         else s for s in t.sizes]})  # fmt: skip


def named(letter: str, new: list[Any], there: list[Any]) -> list[Any]:
    """New entries, with ids that nothing has yet, also not after several changes."""
    n = max([len(there), *(int(x.id[1:]) for x in there if re.fullmatch(letter + r"\d+", x.id))])
    return [x.model_copy(update={"id": f"{letter}{n + i}"}) for i, x in enumerate(new, 1)]


def change(goal: str, words: str, wish: Wish, model: Any = None, spec: RequirementsSpec | None = None) -> Wish:
    """The same thing, with what the user wants different in it. What they didn't mention stays."""
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agents import Unusable, _agent

    was = settled(wish)
    doing.say("Reading what should change")
    now = was.model_dump_json(exclude_defaults=True, exclude={"sources", "program"})
    try:
        plan = _agent("change", Change, model).run_sync(f"The goal:\n{goal}\n\nThe drawing:\n{now}\n\nWhat the user wants changed:\n{words}").output
    except UnexpectedModelBehavior as e:
        raise Unusable("It didn't send a plan we can use. Try again, or say it in other words.") from e
    if plan.cant:
        raise Refused(plan.cant)
    kept = [a for a in was.asks if a.id not in plan.replaced]
    new = named("c", asked(words, plan.asks), was.asks)
    asks, missing = [*kept, *new][-32:], lacking(plan.parts)
    if missing or plan.questions:
        doing.say("Looking up on the web what the change needs")
    found, facts = together([lambda: scout(missing, model) if missing else [], lambda: study(f"{goal}\n{words}", plan.questions, model, None, plan.papers)])
    have = {(f.quote, f.url) for f in was.sources}
    fresh = named("n", [f for f in facts if (f.quote, f.url) not in have], was.sources)
    facts = [*was.sources[: 40 - len(fresh)], *fresh]  # the first ones are those something rests on
    told, parts = _told(f"{goal}\n\nWhat the user wants changed now:\n{words}", asks, facts), offer(plan.parts, found) or "Nothing new has to be bought."
    circuit, sketch = was.circuit, was.program
    if plan.circuit:
        doing.say("Changing the circuit")
        before = f"\n\nThe circuit it has now. Keep what the change doesn't touch:\n{circuit.model_dump_json(exclude_defaults=True)}" if circuit else ""
        circuit = wire(told + before, parts, facts, model, plan.program or sketch is not None, was.air is not None) or circuit
    now = Shopping(floats=was.water is not None, flies=was.air is not None, drives=was.ground is not None)
    jobs = [lambda: _draw(told, wish, parts, asks, facts, circuit, now, model, spec, (was, words))]
    if circuit and circuit.controller and circuit.board in BOARDS and not look(circuit).wrong and (plan.program or sketch and circuit != was.circuit):
        before = f"\n\nThe program it has now. Keep what the change doesn't touch:\n{sketch.model_dump_json(exclude_defaults=True)}" if sketch else ""
        jobs.append(lambda: code(told + before, circuit, model) or sketch)
    doing.say("Changing the drawing" + (" and the program" if len(jobs) > 1 else ""))
    thing, *more = together(jobs)
    thing = thing.model_copy(update={"circuit": circuit, "program": more[0] if more else sketch, "sources": _used(thing, circuit, facts), "tuned": None})
    return wish.model_copy(update={"drawn": thing, "ready": None, "own": {}})


def _used(thing: Thing, c: Circuit | None, facts: list[Source]) -> list[Source]:
    """The facts that something rests on come first. The others stay too: they were read, and the reader may want them."""
    use = {s.source for s in [*thing.sizes, *thing.goals, *(c.devices if c else [])]} | set(thing.concept.sources if thing.concept else [])
    return sorted(facts, key=lambda f: f.id not in use)


class Fix(BaseModel):
    """Only what changes. The rest of the drawing stays."""

    sizes: list[Size] = Field([], description="changed or new ones, whole. The id says which one it replaces")
    pieces: list[Piece] = Field([], description="changed or new ones, whole, with all their shapes. The id says which one it replaces")
    goals: list[Goal] = Field([], description="changed or new ones, whole. The label says which one it replaces")
    asks: list[Ask] = Field([], description="changed answers, by id")
    gone: list[str] = Field([], max_length=20, description="ids of sizes and pieces and labels of goals that are taken out")
    about: str | None = Field(None, max_length=400, description="only when the old one isn't true any more: what the thing is and the idea behind it, "
                              "for somebody who never saw an earlier drawing. Not what you corrected")  # fmt: skip
    concept: Concept | None = None
    water: Water | None = None
    air: Air | None = None
    ground: Ground | None = None
    heat: Heat | None = None
    aim: Aim | None = None
    loads: list[Load] | None = Field(None, description="all of them")
    joins: list[Join] | None = Field(None, description="all of them")
    moves: list[Move] | None = Field(None, description="all of them")
    open: list[Open] | None = Field(None, description="all of them")
    plan: list[Stage] | None = Field(None, description="all of them")
    buy: list[Buy] | None = Field(None, description="all of them")
    steps: list[str] | None = Field(None, description="all of them")
    care: list[str] | None = Field(None, description="all of them")
    stands: bool | None = None


WHOLE = ("about", "concept", "water", "air", "ground", "heat", "aim", "loads", "joins", "moves", "open", "plan", "buy", "steps", "care", "stands")


NEWS = re.compile(r"^(?:I )?(?:fixed|corrected|moved|changed|raised|lowered|shortened|widened|added|removed)\b|\bno longer\b"
                  r"|\b(?:is|are|has|have|fits?|lies?|sits?) now\b|\bnow (?:is|are|has|have|fits?|lies?|sits?)\b", re.I)  # fmt: skip


def fixed(thing: Thing, f: Fix) -> Thing:
    """The drawing with the correction in it. A new size goes in front of the first one that uses it."""
    gone, out = set(f.gone), thing.model_dump()
    for key, name in (("sizes", "id"), ("pieces", "id"), ("goals", "label"), ("asks", "id")):
        new = {x[name]: x for x in (y.model_dump() for y in getattr(f, key))}
        rows = [new.pop(x[name], x) for x in out[key] if x[name] not in gone or x[name] in new]
        for id, x in new.items():
            at = next((i for i, r in enumerate(rows) if id in names(r["value"])), len(rows)) if key == "sizes" else len(rows)
            rows.insert(at, x)
        out[key] = rows
    return Thing.model_validate(out | {k: v for k in WHOLE if (v := f.model_dump()[k]) is not None})


def _hub(c: Circuit) -> list[str]:
    try:
        from .things import hub
    except ImportError:  # laying copper needs numpy
        return []
    return [x] if (x := hub.size(c)) else []


def _draw(told: str, wish: Wish, parts: str, asks: list[Ask], facts: list[Source], circuit: Circuit | None, brief: Shopping, model: Any,
          spec: RequirementsSpec | None, was: tuple[Thing, str] | None = None) -> Thing:  # fmt: skip
    """`was` is a drawing that is there already, and what should be different in it."""
    from pydantic_ai import ModelRetry, RunContext
    from pydantic_ai.exceptions import UnexpectedModelBehavior

    from .agents import Unusable, _agent

    best: list[tuple[int, Thing]] = []
    start = time.monotonic()

    def judged(thing: Thing) -> tuple[Thing, list[str]]:
        first = not best and not was
        thing, bad = fill(thing.model_copy(update={"circuit": None, "program": None, "tuned": None}))
        thing, more = answered(thing, asks, circuit, first)
        thing, also = cited(thing, facts)
        bad += more + also + placed(thing, circuit) + (reasoned(thing, facts) if first else [])
        if brief.floats and not thing.water:
            bad.append("It floats or dives, so `water` can't be empty. Name the pieces of the hull, its speed, and for what dives its `depth`.")
        if brief.flies and not thing.air:
            bad.append("It flies, so `air` can't be empty. Fill in its `rotors`, its `wings` if it has any, and the `speed` it flies at with them.")
        if brief.drives and not thing.ground:
            bad.append("It drives, so `ground` can't be empty. Name its wheels and their motors, the `speed` and `slope` it has to manage, and the `floor`.")
        elif thing.ground and thing.ground.load is None and thing.loads:
            bad.append("`ground.load` is empty, so slope, speed and power count without what it carries. Give the kg and the piece they lie `on`, or 0.")
        if first and circuit and not thing.heat and any(p.inside for p in thing.pieces):
            bad.append("There are electronics in a housing, so fill in `heat`: the pieces of the housing and the watts that turn into heat in it.")
        if first and thing.sizes and not any(s.tune for s in thing.sizes):
            bad.append("No size has `tune: true`. Mark the ones that only engineering decides, so that code can look for better values.")
        sums = wrong(thing, wish.model_copy(update={"drawn": thing, "ready": None}), first, spec)
        if sums and not any(b.startswith("It can't be drawn") for b in sums):  # a few numbers may be all it takes, and code finds those faster
            better = repaired(thing, wish, spec)
            if better is not thing:
                thing, sums = better, wrong(better, wish.model_copy(update={"drawn": better, "ready": None}), first, spec)
        bad += sums
        if not any(b.startswith("It can't be drawn") for b in bad):
            best.append((len(bad), thing))
        return thing, bad

    bed = " × ".join(f"{v:g}" for v in wish.printer_mm)
    ask = [told, f"The user's printer: {bed} mm.", f"Parts from the list:\n\n{parts}"]
    if limit := spec and {k: v for k, v in spec.constraints.model_dump().items() if v and k in ("max_budget_usd", "max_mass_g", "max_footprint_mm")}:
        ask.append(f"Limits for the whole thing, with everything that sticks out: {limit}")
    if brief.aim:
        ask.append(f"Proposal for `aim`: {brief.aim}")
    if circuit:
        ask.append(f"The circuit:\n{circuit.model_dump_json(exclude_defaults=True)}")
        ask += _hub(circuit)

    def mended(old: Thing, rules: str, says: str) -> Thing:
        agent = _agent("draw", Fix, model, rules, retries=2)

        @agent.output_validator
        def fits_in(ctx: RunContext[None], f: Fix) -> Fix:
            try:
                fixed(old, f)
            except ValidationError as e:
                raise ModelRetry(f"With that the drawing isn't valid any more: {e}") from e
            if f.about and NEWS.search(f.about):  # it stands on top of the page, where nobody knows what was there before
                if not ctx.retry:
                    raise ModelRetry("`about` tells what you corrected. Say what the thing is and the idea behind it, or leave `about` out.")
                f.about = None
            return f

        drawing = old.model_dump_json(exclude_defaults=True, exclude={"sources", "circuit", "program"})
        return fixed(old, agent.run_sync("\n\n".join([*ask, f"Your drawing:\n{drawing}", says])).output)

    try:
        if was:
            now, bad = judged(mended(was[0], CHANGE, f"What the user wants changed:\n{was[1]}"))
        else:
            now, bad = judged(_agent("draw", Thing, model, examples(), retries=3).run_sync("\n\n".join(ask)).output)
    except UnexpectedModelBehavior as e:
        raise Unusable("It didn't send a drawing we can use. Try again, or say it in other words.") from e

    for n in range(2, TRIES + 2):
        if not bad or best and time.monotonic() - start > ENOUGH:
            break
        doing.say(f"Correcting the drawing, because the checks found {len(bad)} mistake{'s' * (len(bad) > 1)}. Try {n} of {TRIES + 1}")
        try:
            then = mended(now, CORRECT, "The checks found this. Correct it:\n" + "\n".join(f"- {b}" for b in bad[:14]))
        except doing.Stopped:
            raise
        except RuntimeError as e:  # a plan's limit, a broken line or a useless answer. What is drawn already is worth more than nothing
            if spec and not isinstance(e, UnexpectedModelBehavior):
                spec.assumptions_made.append(f"The corrections ended early, so what still fails may have an easy answer. {e}")
            break
        now, bad = judged(then)
    if not best:
        raise Unusable("It couldn't draw this so that the shapes work out. Say more about its size and what it must do, and try again.")
    return min(best, key=lambda x: x[0])[1]


CORRECT = """
This time you get your own drawing back, with what the checks found. Answer with a `Fix`: only what changes, everything else stays as it is.
Work out each correction with the numbers in the message before you write it. Look at what else hangs on a size before you change it, so that
nothing new breaks. When two pieces want the same room, move or shorten one by the overlap and 0.3 mm more.
"""


CHANGE = """
This time you get a drawing that is finished, and what the user wants changed in it. Answer with a `Fix`: only what changes, everything else stays as
it is. Do all of what the user asks and nothing they didn't ask: parts, looks and sizes they don't mention stay. Look at what hangs on what you
change. Sizes, goals, loads, moves, steps and texts that wouldn't be true any more have to change too. Every request in the list needs an answer in
`asks`, so send the answers to the new ones. A size the user names now is theirs: set it, and leave `tune` out.
"""


def repaired(thing: Thing, wish: Wish, spec: RequirementsSpec | None = None) -> Thing:
    """What code can put right by itself: parts that overlap by a hair, and sizes that only engineering decides."""
    from .things.nudge import nudged
    from .things.tune import tune

    thing = nudged(thing, wish)
    now = {"vehicle_type": "object", "object": wish.model_copy(update={"drawn": thing, "ready": None, "own": {}})}
    spec = (spec or RequirementsSpec(vehicle_type="object")).model_copy(update=now)
    then = tune(spec, 15, repair=True)
    return thing if then is spec or not then.object or then.object.drawn == thing else then.object.drawn  # type: ignore[return-value]
