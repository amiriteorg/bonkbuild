"""How a thing is written down. Lengths in mm, angles in degrees, z up. Any number may be a sum of the sizes' names."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from . import sums


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _plain(v: object) -> object:
    """These travel in shared links and end up on the page and in files."""
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f<>|`]+", " ", v).strip() if isinstance(v, str) else v


Id = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,23}$")]
Word = Annotated[str, BeforeValidator(_plain), Field(min_length=1, max_length=60)]
Line = Annotated[str, BeforeValidator(_plain), Field(max_length=400)]
Num = Annotated[float | str, Field(description="a number, or a sum such as `w / 2 - 3`")]
Point = tuple[Num, Num]
Spot = tuple[Num, Num, Num]

GIVEN = {"g": 9.81, "gap": 0.3, "pla": 15.0, "wood": 10.0}  # g; room around a printed part that has to slide in; what we load a material with, in MPa
WHOLE = ("all_grams", "all_usd", "all_long", "all_wide", "all_high")  # what the drawing comes to, for goals


class Size(Strict):
    """One number of the thing that has a name. A plain number is a choice. A sum is worked out, until the user sets it."""

    id: Id
    label: Word
    value: Num
    min: float | None = None
    max: float | None = None
    unit: Annotated[str, Field(max_length=8)] = "mm"
    whole: bool = Field(False, description="only whole numbers make sense, such as a count")
    only: Annotated[list[float], Field(min_length=2, max_length=12)] | None = Field(
        None, description="the values shops sell, such as thicknesses of plywood. Only used to suggest one"
    )
    result: bool = Field(False, description="something to know, such as how many liters go in. Nobody can set it")
    hide: bool = Field(False, description="a step in between that only the drawing needs")
    why: Line = Field("", description="what it does and what happens when it changes, in one or two plain sentences")
    say: Annotated[str, Field(max_length=200)] = Field("", description="words in a goal that this number belongs to")
    turn_on: Annotated[str, Field(max_length=200)] = Field("", description="for a switch, from 0 to 1: words that turn it on")


class Shape(Strict):
    """One step: add material, cut it away, or keep only what is inside. Everything stands on its z, centered in x and y."""

    do: Literal["add", "cut", "keep"] = "add"
    kind: Literal["box", "cylinder", "ball", "outline", "spin", "gear", "screw", "hull"]
    size: Spot | None = Field(None, description="box: x, y, z")
    d: Num | None = Field(None, description="cylinder, ball: diameter")
    d2: Num | None = Field(None, description="cylinder: diameter at the top, for a cone")
    h: Num | None = Field(None, description="cylinder, outline, gear, screw: how high it goes")
    round: Num | None = Field(None, description="box, outline: radius of the upright edges")
    points: Annotated[list[Point], Field(min_length=3, max_length=120)] | None = Field(
        None, description="outline: corners x, y, pulled up by h. spin: radius and height, turned around z"
    )
    twist: Num | None = Field(None, description="outline: degrees it turns on the way up")
    top: Num | None = Field(None, description="outline: how large the top is, 1 is the same as the bottom")
    teeth: Num | None = None
    module: Num | None = Field(None, description="gear: tooth size. Two gears that mesh need the same")
    screw: Literal["M3", "M4", "M5", "M6", "M8", "wood4", "wood5"] | None = Field(None, description="screw: a clear hole with room for a flat head at the top")
    of: Annotated[list[Shape], Field(min_length=1, max_length=12)] | None = Field(None, description="hull: skin stretched around these")
    at: Spot = (0.0, 0.0, 0.0)
    turn: Spot = Field((0.0, 0.0, 0.0), description="turned around x, then y, then z, before it is moved to `at`")
    n: Num | None = Field(None, description="how many")
    step: Spot | None = Field(None, description="with n: from one to the next")
    ring: bool = Field(False, description="with n: spread around z instead")
    mirror: Literal["x", "y", "xy"] | None = Field(None, description="once more on the other side of x = 0, y = 0 or both")
    when: Num | None = Field(None, description="left out when this is 0")


class Piece(Strict):
    """One part, drawn the way it is made: lying on z = 0. `at` says where it goes when the thing is put together."""

    id: Id
    label: Word
    make: Literal["print", "cut", "buy", "board"] = Field(
        "print", description="cut: a flat board of wood, its thickness along z. buy: something from a shop, drawn as the room it takes. board: a circuit board"
    )
    material: Literal["pla", "petg", "plywood", "pine"] = Field("pla", description="for print and cut")
    grams: Num | None = Field(None, description="buy, board: what one weighs")
    usd: Num | None = Field(None, description="buy, board: what one costs, roughly")
    look: Literal["white", "black", "gray", "metal", "glass", "green", "blue", "orange", "red"] | None = None
    shapes: Annotated[list[Shape], Field(min_length=1, max_length=60)]
    at: Annotated[list[tuple[Num, Num, Num, Num, Num, Num]], Field(min_length=1, max_length=40)] = Field(
        [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)], description="x, y, z and the turn around x, y, z, once per copy"
    )
    step: Spot | None = Field(None, description="with n: one copy after the other, from the first `at`")
    n: Num | None = None
    inside: Id | None = Field(None, description="the piece it has to stay within, such as the housing")
    note: Line = Field("", description="what to watch out for when making it, or what exactly to buy")
    part: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")] | None = Field(None, description="buy: its id in the parts list")
    url: Annotated[str, Field(pattern=r"^https://[^\s<>\"']{4,300}$")] | None = Field(None, description="leave this out, the program fills it in")


class Load(Strict):
    """A weight on it, and how it is held. It is checked as a beam between the two points."""

    kg: Num
    label: Word = "The weight"
    how: Literal["arm", "span"] = Field("arm", description="arm: held at one end. span: resting on both ends")
    piece: Id | None = Field(None, description="the piece that carries it. Left out: all of them together")
    held: Spot = Field(description="where it is held, in the finished thing")
    pulls: Spot = Field(description="arm: where the weight hangs. span: the other support")
    spread: bool = Field(False, description="span: over the whole length instead of in the middle")
    screws: Num | None = Field(None, description="arm on a wall: how many screws take the pull")
    lever: Num | None = Field(None, description="arm on a wall: from those screws down to the lower edge")


class Buy(Strict):
    name: Word
    n: Num = 1.0
    why: Line = ""


class Goal(Strict):
    """Something the user asked for that a sum can answer: hours, grams, liters, meters per second."""

    label: Word
    value: Num = Field(
        description="the sum that says what this thing reaches, from the sizes and from all_grams, all_usd, all_long, all_wide and all_high of the whole thing"
    )
    at_least: Num | None = None
    at_most: Num | None = None
    unit: Annotated[str, Field(max_length=12)] = ""
    why: Line = Field("", description="the reasoning in plain words, and what was left out of the sum")

    @model_validator(mode="after")
    def _one(self) -> Goal:
        if self.at_least is None and self.at_most is None:
            raise ValueError(f"{self.label}: say at_least or at_most")
        return self


class Open(Strict):
    """Something nobody has shown yet, for this thing."""

    what: Line
    test: Line = Field(description="the cheapest experiment that would settle it, and which result is good enough")
    kind: Literal["unproven", "maker", "law", "danger"] = Field(
        "unproven",
        description="maker: only a company with special equipment can make it. law: it needs approval or a license. danger: someone can get hurt",
    )
    when: Num | None = Field(None, description="only counts when this isn't 0")


class Stage(Strict):
    """One prototype on the way from an idea to the thing. The next one only makes sense once this one worked."""

    title: Word
    text: Line
    shows: Line = Field("", description="what is known after it that wasn't before")


class Thing(Strict):
    name: Word
    new: bool = Field(False, description="an invention: it can't be made from this alone, or whether it works isn't known")
    about: Line = Field("", description="what it is and the idea behind it, in one or two sentences")
    sizes: Annotated[list[Size], Field(max_length=24)] = []
    pieces: Annotated[list[Piece], Field(min_length=1, max_length=40)]
    goals: Annotated[list[Goal], Field(max_length=16)] = []
    loads: Annotated[list[Load], Field(max_length=4)] = []
    open: Annotated[list[Open], Field(max_length=12)] = Field([], description="for something new: everything that isn't proven")
    plan: Annotated[list[Stage], Field(max_length=10)] = Field([], description="for something new: the prototypes, the riskiest question first")
    buy: Annotated[list[Buy], Field(max_length=12)] = []
    steps: Annotated[list[Line], Field(max_length=16)] = Field([], description="how to put it together, after the pieces are made")
    stands: bool = Field(True, description="it stands on z = 0 by itself. False for what is screwed on, hung up or held")
    care: Annotated[list[Line], Field(max_length=6)] = Field([], description="what can go wrong or hurt someone")

    @model_validator(mode="after")
    def _names(self) -> Thing:
        for what, ids in (("sizes", [s.id for s in self.sizes]), ("pieces", [p.id for p in self.pieces])):
            if twice := {i for i in ids if ids.count(i) > 1}:
                raise ValueError(f"two {what} are called {', '.join(sorted(twice))}")
        if bad := ({s.id for s in self.sizes} & ({*GIVEN, *WHOLE} | {*sums.CALLS})):
            raise ValueError(f"a size can't be called {', '.join(sorted(bad))}")
        return self

    def numbers(self, own: dict[str, float] | None = None) -> dict[str, float]:
        """Every size, worked out from top to bottom. `own` are the ones the user set."""
        known, own = GIVEN | {"pla": 13.0 if any(p.make == "print" and p.material == "petg" for p in self.pieces) else 15.0}, own or {}
        for s in self.sizes:
            v = own[s.id] if s.id in own and not s.result else sums.value(s.value, known)
            v = max(v, s.min) if s.min is not None else v
            v = min(v, s.max) if s.max is not None else v
            known[s.id] = float(round(v)) if s.whole else v
        return known


Bed = Annotated[float, Field(ge=50, le=2000)]


class Wish(Strict):
    """What the user wants made: a ready thing by its name, or one that was drawn for them, and the sizes they set."""

    ready: Id | None = None
    drawn: Thing | None = None
    own: Annotated[dict[Id, float], Field(max_length=24)] = {}
    plastic: Literal["pla", "petg"] | None = Field(None, description="for everything that is printed. petg: outdoors, in a car, in warm water")
    printer_mm: tuple[Bed, Bed, Bed] = (220, 220, 250)
