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
WET = ("all_draft", "all_deck", "all_gm", "all_back", "all_drag", "all_lift")  # and what the water does to it: mm, mm, mm, degrees, N at its speed, g
FLIES = ("all_hover", "all_cruise", "all_spare", "all_stall")  # W to hover, W to fly level, full thrust in times its weight, m/s it needs at least
DRIVES = ("all_drive", "all_fast", "all_climb")  # W to drive on the flat, m/s at full power, degrees it can climb
WHOLE = ("all_grams", "all_usd", "all_long", "all_wide", "all_high", *WET, *FLIES, *DRIVES, "all_warm")  # what the drawing comes to, for goals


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
    tune: bool = Field(
        False, description="only engineering decides it, such as a wall, a rib or a ratio, so the program may look for a better value between min and max"
    )
    source: Id | None = Field(None, description="the id of the fact this number is from")


class Shape(Strict):
    """One step: add material, cut it away, or keep only what is inside. Everything stands on its z, centered in x and y."""

    do: Literal["add", "cut", "keep"] = "add"
    kind: Literal["box", "cylinder", "ball", "outline", "spin", "gear", "screw", "hull", "loft"]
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
    of: Annotated[list[Shape], Field(min_length=1, max_length=12)] | None = Field(None, description="hull: skin around all. loft: from each to the next")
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
    make: Literal["print", "cut", "saw", "buy", "board"] = Field(
        "print",
        description="cut: a flat board of wood or plate of metal or carbon, its thickness along z. saw: a length of metal or carbon tube, bar or section. "
        "buy: something from a shop, drawn as the room it takes. board: a circuit board",
    )
    material: Literal["pla", "petg", "plywood", "pine", "steel", "aluminium", "carbon"] = Field("pla", description="for print, cut and saw")
    grams: Num | None = Field(None, description="buy, board: what one weighs")
    usd: Num | None = Field(None, description="buy, board: what one costs, roughly. The program fills in what a meter of a sawn piece costs")
    wet_grams: Num | None = Field(None, description="buy, outside the hull of what dives: what one weighs under water. Below 0: it floats")
    rated: Num | None = Field(None, description="buy, in the hull of what dives: how many m deep its maker says it may go")
    look: Literal["white", "black", "gray", "metal", "glass", "green", "blue", "orange", "red"] | None = None
    shapes: Annotated[list[Shape], Field(min_length=1, max_length=60)]
    at: Annotated[list[tuple[Num, Num, Num, Num, Num, Num]], Field(min_length=1, max_length=40)] = Field(
        [(0.0, 0.0, 0.0, 0.0, 0.0, 0.0)], description="x, y, z and the turn around x, y, z, once per copy"
    )
    step: Spot | None = Field(None, description="with n: one copy after the other, from the first `at`")
    n: Num | None = None
    apart: bool = Field(False, description="it belongs to the thing but isn't in or on it, such as a remote control, a charger or a tool")
    inside: Id | None = Field(None, description="the piece it has to stay within, such as the housing")
    note: Line = Field("", description="what to watch out for when making it, or what exactly to buy")
    part: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")] | None = Field(None, description="buy, saw: its id in the parts list")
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
    aside: bool = Field(False, description="span: it pushes level against the piece instead of down on it, such as soil, wind or someone who leans on it")
    strip: Num | None = Field(
        None, description="span: a weight on one spot of a wide board, such as a table top: mm of its width that help. About 100 plus 0.6 times the way "
                          "between its supports")  # fmt: skip
    edge: Num | None = Field(None, description="kg of a person who can also sit, stand or lean near the edge of `piece`. The thing mustn't tip over then")
    screws: Num | None = Field(None, description="arm on a wall: how many screws take the pull")
    lever: Num | None = Field(None, description="arm on a wall: from those screws down to the lower edge")


class Join(Strict):
    """What holds two pieces together where weight goes through: bolts, screws, inserts, a weld or glue."""

    label: Word = "Joint"
    how: Literal["bolts", "weld", "screws", "inserts", "glue"] = Field(
        "bolts", description="screws: they cut their own thread in pine, plywood or printed plastic. inserts: threads that are melted into printed plastic"
    )
    kg: Num = Field(description="what weighs on this one joint, across the bolts or along the seam")
    arm: Num = Field(0.0, description="mm from the joint out to where that weight hangs or stands. It tries to tip the joint open")
    out: Num = Field(0.0, description="kg that pull the two pieces straight apart")
    piece: Id = Field(description="the thinner or weaker of the two pieces. Its material counts. screws and inserts: the piece they end in")
    wall: Num = Field(0.0, description="mm of that piece's wall at the joint. screws: mm of the other piece, the one they go through first. "
                      "inserts: mm of plastic around each, at least 2.4. glue: leave it out")  # fmt: skip
    n: Num = Field(1.0, description="bolts, screws and inserts: how many there are")
    d: Num = Field(8.0, description="bolts, screws and inserts: the thread in mm, 8 for M8")
    deep: Num | None = Field(None, description="screws: mm that they go into `piece`, in wood at least 6 times `d`. inserts: how long they are")
    end: bool = Field(False, description="screws and glue: into the end of a board, where screws hold a third and nothing that pulls, and glue holds nothing")
    grade: Literal["4.6", "8.8", "10.9", "a2-70"] = Field("8.8", description="bolts: the class on the head. a2-70 is stainless")
    top: Num = Field(1.0, description="bolts, screws and inserts with an arm: how many of them are pulled")
    lever: Num | None = Field(None, description="bolts, screws and inserts with an arm: mm from the pulled ones to the edge that it tips over")
    seam: Num = Field(2.0, description="weld: how thick, in mm. No thicker than the wall")
    high: Num | None = Field(None, description="weld: how long it is on each side, in the direction of the weight. glue: how long the glued face is that way")
    wide: Num = Field(0.0, description="weld: how long it is at the top and at the bottom, 0 if it is only on the sides. glue: how wide the glued face is")

    @model_validator(mode="after")
    def _whole(self) -> Join:
        if self.how == "weld" and self.high is None:
            raise ValueError("a weld in `joins` needs `high`")
        if self.how == "glue" and (self.high is None or self.wide in (0, "0")):
            raise ValueError("glue in `joins` needs `high` and `wide`")
        if self.how != "glue" and self.wall in (0, "0"):
            raise ValueError(f"{self.how} in `joins` need `wall`")
        if self.how not in ("weld", "glue") and self.arm not in (0, "0") and self.lever is None:
            raise ValueError(f"{self.how} in `joins` with an `arm` need `lever`")
        if self.how in ("screws", "inserts") and self.deep is None:
            raise ValueError(f"{self.how} in `joins` need `deep`")
        return self


class Joint(Strict):
    """Where some pieces turn or slide. Drawn where they are, they are at 0."""

    pieces: Annotated[list[Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,23}(\.[1-9][0-9]?)?$")]], Field(min_length=1, max_length=24)] = Field(
        description="ids of all pieces it carries, with what is fixed to them. `leg.2` is only the second copy"
    )
    how: Literal["turn", "slide"] = "turn"
    axis: Spot = Field((0.0, 0.0, 1.0), description="turn: along the shaft, right-handed. slide: the way it goes")
    at: Spot = Field((0.0, 0.0, 0.0), description="turn: a point on the shaft, in the finished thing")
    by: Num = Field(description="degrees or mm at the end of the move. Or a sum with `way`, which goes from 0 to 1, such as `30 * sin(360 * way)`")
    load: Num | None = Field(None, description="N·m or N it has to work against, besides the weight of its pieces: what it lifts, carries or pushes")
    gives: Num | None = Field(None, description="N·m or N that its motor or spring has there, after the gears")


class Move(Strict):
    """Something it does when it is used: a lid that opens, a rudder, one step of a leg, gears that turn."""

    label: Word
    joints: Annotated[list[Joint], Field(min_length=1, max_length=16)] = Field(
        description="everything that moves at the same time. A piece in several joints: its own joint first, then the one that carries it along"
    )
    loop: bool = Field(False, description="it goes round and starts again. False: there and back")
    off: list[Word] = Field([], max_length=40, description="pieces that are taken off before, such as propellers before the arms fold. "
                             "`prop`, or `prop.1` for one of several")  # fmt: skip


class Buy(Strict):
    name: Word = Field(description="with its size. A number that follows from the sizes is a sum in braces: `Wood screw 4 × {t + 27} mm`")
    n: Num = 1.0
    why: Line = ""


class Goal(Strict):
    """Something the user asked for that a sum can answer: hours, grams, liters, meters per second."""

    label: Word
    value: Num = Field(
        description="the sum that says what this thing reaches, from the sizes and all_grams, all_usd, all_long, all_wide and all_high of the whole thing. "
        "With `water` also all_draft, all_deck, all_gm in mm, all_drag in N at its speed and all_back: degrees it can be tipped and still come back. "
        "With `depth` all_lift: grams it floats up with, below 0 it sinks. "
        "With `air` all_hover and all_cruise: W from the battery to hover and to fly level, all_spare: its full thrust in times its weight, all_stall in m/s. "
        "With `ground` all_drive: W from the battery to drive on the flat, all_fast: its highest speed in m/s, all_climb: the steepest slope in degrees. "
        "With `heat` all_warm: °C of the air in its housing"
    )
    at_least: Num | None = None
    at_most: Num | None = None
    unit: Annotated[str, Field(max_length=12)] = ""
    why: Line = Field("", description="the reasoning in plain words, and what was left out of the sum")
    source: Id | None = Field(None, description="the id of the fact the sum rests on")
    target: bool = Field(False, description="the limit is only what you aim for. Not from the user, and no limit of a part, a fact or physics")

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


class Ask(Strict):
    """One thing the user asked for, in their own words, and what becomes of it."""

    id: Id
    words: Line = Field(description="copied from the goal, word for word")
    means: Line = Field("", description="what that means for the design, as something one can check")
    by: Annotated[str, Field(max_length=60)] = Field("", description="what answers it: the label of a goal or a move, or the id of a size, a piece or a device")
    how: Line = Field("", description="how, in one sentence. If it isn't met, why not")
    code: bool = Field(False, description="the program of the controller does it, or a part of it")
    unmet: bool = Field(False, description="this design doesn't do it")
    expert: bool = Field(False, description="nobody asked for it, but whoever knows such things would look at it")


class Source(Strict):
    """A fact that was looked up, with the words of the page that say it."""

    id: Id
    says: Line
    quote: Line
    url: Annotated[str, Field(pattern=r"^https://[^\s<>\"']{4,300}$")]


class Pin(Strict):
    name: Annotated[str, BeforeValidator(_plain), Field(min_length=1, max_length=24)] = Field(description="as it is printed on the part or in its data sheet")
    does: Literal["power_in", "power_out", "ground", "io", "in", "out", "passive"]
    low: float | None = Field(None, description="power_in: least volts it works with. power_out: least volts it gives")
    high: float | None = Field(None, description="power_in and in: most volts it survives. power_out, out and io: most volts it gives")
    ma: float | None = Field(None, ge=0, description="power_in: most it draws. power_out: most it can give")
    gpio: Annotated[int, Field(ge=0, le=120)] | None = Field(None, description="controller only: the number the program uses for it")


class Device(Strict):
    """One part of the circuit."""

    id: Id
    label: Word
    part: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9._-]{0,79}$")] | None = Field(None, description="its id in the parts list")
    value: Annotated[str, BeforeValidator(_plain), Field(max_length=24)] = Field("", description="for a resistor, a capacitor or a fuse: 10 kΩ, 100 µF, 5 A")
    does: Line = Field("", description="what it is there for")
    pins: Annotated[list[Pin], Field(min_length=1, max_length=48)] = Field(description="only the pins that are connected")
    through: list[tuple[str, str]] = Field([], max_length=8, description="pairs of pins that current passes between, as in a switch, a fuse, a diode or a coil")
    address: Annotated[str, Field(pattern=r"^0x[0-9A-Fa-f]{2}$")] | None = Field(None, description="its address on an I2C bus")
    source: Id | None = Field(None, description="the id of the fact its pins or its circuit are from")


class Wire(Strict):
    """Pins that are connected with each other."""

    id: Id = Field(description="short and telling, such as BAT, V3V3, GND, SDA or MOTOR_L_PWM. A signal of the controller gets this name in the program")
    pins: Annotated[list[Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,23}\..{1,24}$")]], Field(min_length=2, max_length=24)] = Field(
        description="device.pin, such as `mcu.3V3`"
    )
    note: Line = Field("", description="wire thickness for large currents, or what to watch out for")


class Circuit(Strict):
    devices: Annotated[list[Device], Field(min_length=1, max_length=28)]
    wires: Annotated[list[Wire], Field(max_length=60)]
    controller: Id | None = Field(None, description="the device that runs the program")
    board: Annotated[str, Field(pattern=r"^[a-z0-9_-]{2,40}$")] | None = Field(None, description="which board the program is compiled for")
    notes: Annotated[list[Line], Field(max_length=8)] = []


class Program(Strict):
    """The sketch for the controller. pins.h and platformio.ini are written by code, from the circuit."""

    main: Annotated[str, Field(min_length=20, max_length=40_000)] = Field(description="src/main.cpp")
    libs: Annotated[list[Annotated[str, Field(pattern=r"^[\w.-]{1,60}/[\w .+-]{1,60}@\^?\d[\w.+-]{0,20}$")]], Field(max_length=12)] = Field(
        [], description="libraries, such as `adafruit/Adafruit NeoPixel@^1.12.0`"
    )
    use: Annotated[list[Line], Field(max_length=10)] = Field([], description="how to use it once it runs: buttons, lights, commands")


class Aim(Strict):
    """What a better design has less of, or more of, when everything asked for is met."""

    value: Num = Field(description="a sum such as all_grams, all_usd or `hours`")
    most: bool = Field(False, description="more is better")
    label: Word
    unit: Annotated[str, Field(max_length=12)] = ""
    why: Line = Field("", description="which words of the user ask for this, or why it is a sensible aim here")


class Water(Strict):
    """For everything that floats or dives. Code puts the drawn hull into water: how deep it sits, whether it stays upright and level, and its
    drag. For what dives: whether it hovers, which way it hangs, and how hard the water presses."""

    hull: Annotated[list[Id], Field(min_length=1, max_length=16)] = Field(description="the pieces that keep the water out, with the deck")
    speed: Num | None = Field(None, description="m/s it has to go")
    salt: bool = False
    depth: Num | None = Field(None, description="m it dives to. Leave it out for what stays on the surface")


class Rotor(Strict):
    """A propeller in the air with the motor that turns it. All copies of the piece count. Lying flat it lifts, facing along x it pushes forward."""

    piece: Id = Field(description="the propeller, drawn as the disc it sweeps: full diameter, about 10 mm thick")
    motor: Id | None = Field(None, description="the piece of its motor. With a `part` the program takes kv, ohm, idle and amps from its data sheet")
    d: Num = Field(description="mm, from tip to tip")
    pitch: Num = Field(description="mm it would screw forward in one turn. 5 x 4.5 in is 127 and 114.3")
    blades: Num = 2.0
    volts: Num = Field(description="V of the battery while it works, such as 3.6 for each LiPo cell")
    kv: Num = Field(description="turns per minute and volt")
    ohm: Num | None = Field(None, description="resistance of the motor")
    idle: Num | None = Field(None, description="A the motor takes with nothing on it")
    amps: Num | None = Field(None, description="most A that motor and controller take for a minute or more")


class Air(Strict):
    """For everything that flies. Code works out thrust, power and balance of the propellers, and what the drawn wings carry."""

    rotors: Annotated[list[Rotor], Field(max_length=6)] = []
    wings: Annotated[list[Id], Field(max_length=12)] = Field([], description="every piece that lifts: wings, flaps, tailplane. Not the fin")
    speed: Num | None = Field(None, description="m/s it flies on its wings. x points forward")

    @model_validator(mode="after")
    def _some(self) -> Air:
        if not self.rotors and not self.wings:
            raise ValueError("`air` needs rotors or wings")
        return self


class Wheel(Strict):
    """A wheel, a caster or a sprocket under a track. All copies of the piece count, and each driven one has its own motor."""

    piece: Id = Field(description="drawn in its real size, touching the ground")
    motor: Id | None = Field(None, description="the piece of its motor. With a `part` the program takes rpm, nm, amps and idle from its data sheet")
    volts: Num | None = Field(None, description="driven wheels: V the motor gets at most")
    rpm: Num | None = Field(None, description="turns per minute of the motor's shaft with nothing to do, behind its own gears. Not for a wheel that only rolls")
    nm: Num | None = Field(None, description="N·m that stop that shaft")
    amps: Num | None = Field(None, description="A the motor takes when it is stopped")
    idle: Num | None = Field(None, description="A it takes with nothing to do")
    ratio: Num = Field(1.0, description="turns of that shaft for one turn of the wheel, if there are belts or gears between them")


class Ground(Strict):
    """For everything that drives. Code works out speed, slope, grip and power from the drawn wheels and the weight."""

    wheels: Annotated[list[Wheel], Field(min_length=1, max_length=6)] = Field(description="everything it stands on, also what isn't driven")
    speed: Num | None = Field(None, description="m/s it has to reach. x points forward")
    slope: Num | None = Field(None, description="degrees it has to climb. A ramp for wheelchairs has 5, a steep street 9")
    floor: Literal["hard", "carpet", "packed", "grass", "gravel", "sand"] = Field("hard", description="the worst it has to drive on. packed: firm earth")
    pull: Num | None = Field(None, description="N it drags or pushes besides its own weight")
    load: Num | None = Field(None, description="kg it carries on top of its own weight. 0 when it carries nothing")
    on: Id | None = Field(None, description="the piece the load lies on")
    high: Num = Field(0.0, description="mm from the top of that piece up to the middle of the load")
    grip: Num | None = Field(None, description="share of their load that wheels like these can push with on this floor, from a fact. Else code takes its own")
    roll: Num | None = Field(None, description="share of the weight that rolling these wheels takes on this floor, from a fact. Else code takes its own")
    steers: bool = Field(False, description="wheels turn to steer it, or it has wheels with rollers. False: the wheels of one side run faster")


class Heat(Strict):
    """For what gets warm in a closed housing: electronics, motors, batteries. Code works out how warm the air in it and its walls get."""

    housing: Annotated[list[Id], Field(min_length=1, max_length=6)] = Field(description="the pieces that close it: body, lid, window")
    watts: Num = Field(description="what turns into heat in it over half an hour of its hardest use: nearly all its electronics take, and what motors lose")
    air: Num = Field(30.0, description="°C around it on the warmest day it is used")
    most: Num = Field(60.0, description="°C the air inside may reach. 45 where a lithium battery is charged, 60 where one is used, 70 for most electronics")
    sun: bool = Field(False, description="it stands in the sun, also behind a window")
    sealed: bool = Field(True, description="False: it has openings below and above, so that air goes through")


class Option(Strict):
    """One way to build it that was weighed up."""

    name: Word
    good: Line
    bad: Line


class Concept(Strict):
    """Why it is built like this and not differently."""

    options: Annotated[list[Option], Field(min_length=2, max_length=4)] = Field(description="ways that really differ, with their numbers from the facts")
    chosen: Word = Field(description="the name of one of them")
    why: Line = Field(description="what decided it for this brief, with numbers")
    sources: Annotated[list[Id], Field(max_length=8)] = Field([], description="ids of the facts that decided it")


class Tuned(Strict):
    """What the search for better sizes changed. Written by the program."""

    before: float
    after: float
    tries: int
    sizes: list[Line] = []


class Thing(Strict):
    name: Word
    new: bool = Field(False, description="an invention: it can't be made from this alone, or whether it works isn't known")
    about: Line = Field("", description="what it is and the idea behind it, in one or two sentences")
    concept: Concept | None = Field(None, description="decide this first, before any size")
    sizes: Annotated[list[Size], Field(max_length=24)] = []
    pieces: Annotated[list[Piece], Field(min_length=1, max_length=40)]
    moves: Annotated[list[Move], Field(max_length=6)] = Field([], description="everything that turns or slides when it is used")
    goals: Annotated[list[Goal], Field(max_length=16)] = []
    loads: Annotated[list[Load], Field(max_length=4)] = []
    joins: Annotated[list[Join], Field(max_length=8)] = Field([], description="every joint of metal or carbon that carries weight, and bolts through anything")
    open: Annotated[list[Open], Field(max_length=12)] = Field([], description="for something new: everything that isn't proven")
    plan: Annotated[list[Stage], Field(max_length=10)] = Field([], description="for something new: the prototypes, the riskiest question first")
    buy: Annotated[list[Buy], Field(max_length=12)] = []
    steps: Annotated[list[Line], Field(max_length=16)] = Field([], description="how to put it together, after the pieces are made")
    stands: bool = Field(True, description="it stands on z = 0 by itself. False for what is screwed on, hung up or held")
    care: Annotated[list[Line], Field(max_length=6)] = Field([], description="what can go wrong or hurt someone")
    water: Water | None = Field(None, description="only for what floats")
    air: Air | None = Field(None, description="only for what flies")
    ground: Ground | None = Field(None, description="only for what drives with motors")
    heat: Heat | None = Field(None, description="only for what has electronics, motors or batteries in a housing")
    aim: Aim | None = None
    asks: Annotated[list[Ask], Field(max_length=32)] = Field([], description="every request you were given, with what answers it")
    sources: Annotated[list[Source], Field(max_length=40)] = Field([], description="leave this out, the program fills it in")
    circuit: Circuit | None = Field(None, description="leave this out, it is made separately")
    program: Program | None = Field(None, description="leave this out, it is made separately")
    tuned: Tuned | None = Field(None, description="leave this out, the program fills it in")

    @model_validator(mode="after")
    def _names(self) -> Thing:
        for what, ids in (("sizes", [s.id for s in self.sizes]), ("pieces", [p.id for p in self.pieces])):
            if twice := {i for i in ids if ids.count(i) > 1}:
                raise ValueError(f"two {what} are called {', '.join(sorted(twice))}")
        if bad := ({s.id for s in self.sizes} & ({*GIVEN, *WHOLE} | {*sums.CALLS})):
            raise ValueError(f"a size can't be called {', '.join(sorted(bad))}")
        if self.moves and any(s.id == "way" for s in self.sizes):
            raise ValueError("a size can't be called way, because moves use that")
        if gone := {x.split(".")[0] for m in self.moves for x in [*m.off, *(x for j in m.joints for x in j.pieces)]} - {p.id for p in self.pieces}:
            raise ValueError(f"`moves` names pieces that don't exist: {', '.join(sorted(gone))}")
        if gone := {j.piece for j in self.joins} - {p.id for p in self.pieces}:
            raise ValueError(f"`joins` names pieces that don't exist: {', '.join(sorted(gone))}")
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


class Better(Strict):
    """Sizes of a ready thing that the user left open and the program chose."""

    sizes: dict[Id, float]
    aim: Aim
    tuned: Tuned


class Wish(Strict):
    """What the user wants made: a ready thing by its name, or one that was drawn for them, and the sizes they set."""

    ready: Id | None = None
    drawn: Thing | None = None
    own: Annotated[dict[Id, float], Field(max_length=24)] = {}
    plastic: Literal["pla", "petg"] | None = Field(None, description="for everything that is printed. petg: outdoors, in a car, in warm water")
    printer_mm: tuple[Bed, Bed, Bed] = (220, 220, 250)
    better: Better | None = Field(None, description="leave this out, the program fills it in")
