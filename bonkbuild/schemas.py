"""Shared contracts. The single source of truth between intake, solver, exporters and UI.

Two families:
  * what the user wants  -> RequirementsSpec / Constraints
  * what a part is       -> Part (one YAML file in parts_db/) with a typed `specs` block per category
and one result: VerifiedBuild, which every report, file and screen is rendered from.
"""

from __future__ import annotations

import re
from functools import cached_property
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, HttpUrl, model_validator

from .things.model import Wish

Vehicle = Literal["multirotor", "rover", "fixed_wing", "manipulator", "system", "object"]
Localization = Literal["optical_flow", "tof", "uwb", "gps", "mocap", "vio", "lidar"]
Comms = Literal["esp_now", "wifi", "elrs", "mavlink", "ros2_dds"]
Status = Literal["PASS", "WARN", "FAIL", "UNKNOWN"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- requirements


def _no_nulls(cls: type[BaseModel], data: Any) -> Any:
    """null means "not said", also where a field has a default of its own."""
    if not isinstance(data, dict):
        return data
    keep = {n for f, i in cls.model_fields.items() if i.default is None for n in (f, i.alias)}
    return {k: v for k, v in data.items() if v is not None or k in keep}


class Constraints(Strict):
    """Limits a build must meet. None means "no limit"; the solver never invents one."""

    max_budget_usd: Annotated[float, Field(gt=0)] | None = None
    max_footprint_mm: Annotated[float, Field(gt=0)] | None = None
    max_mass_g: Annotated[float, Field(gt=0)] | None = Field(None, description="with battery and payload")
    min_flight_time_min: Annotated[float, Field(ge=0)] | None = Field(
        None, description="Minutes of hover, cruise or driving, depending on the vehicle."
    )
    min_thrust_to_weight: Annotated[float, Field(ge=1)] = 2.2
    prop_guards_required: bool = False
    localization: list[Localization] = []
    comms_protocol: list[Comms] = []
    payload_mass_g: Annotated[float, Field(ge=0)] = 0.0
    position_hold: bool = Field(False, description="Hold position by itself, on a setup the firmware documents.")
    min_speed_mps: Annotated[float, Field(ge=0)] | None = None
    max_slope_deg: Annotated[float, Field(ge=0, le=45)] | None = None
    min_reach_mm: Annotated[float, Field(gt=0)] | None = None
    drive: Literal["wheels", "tracks"] | None = Field(None, description="rovers only")
    can_print: bool = Field(False, description="The builder has a 3D printer, so parts no shop sells are allowed. Drones only so far.")

    _nulls = model_validator(mode="before")(classmethod(_no_nulls))


class Function(Strict):
    """One thing a system must do. `does` is a key of functions.DOES, or "own:<name>" for a part the user brings."""

    does: Annotated[str, Field(pattern=r"^(own:)?[a-z0-9_]{1,40}$")]
    qty: Annotated[int, Field(ge=1, le=64)] = 1
    needs: dict[str, Annotated[float, Field(gt=0)]] = Field({}, description="how much of it, for example kgcm, ml_min, volts")


class Also(Strict):
    """Something that must be true as well."""

    when: str = Field(description="like in a rule, or `clock` for a part of the day")
    is_: Literal["above", "below", "on", "off"] = Field("on", alias="is")
    value: float | None = Field(None, description="for `clock` the hour it starts at")
    until: Annotated[float, Field(ge=0, le=24)] | None = Field(None, description="`clock` only: the hour it ends at. May be earlier than `value`, for a night")

    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)
    _nulls = model_validator(mode="before")(classmethod(_no_nulls))


class Rule(Strict):
    """When this happens, do that. The firmware is written from these."""

    when: str
    is_: Literal["above", "below", "on", "sets"] = Field("on", alias="is", description="sets: a knob or a joystick that turns `then` up and down")
    value: float | None = None
    then: str
    seconds: Annotated[float, Field(gt=0, le=86400)] | None = Field(None, description="stop again after this long. None: until the condition is over")
    also: Annotated[list[Also], Field(max_length=3)] = Field([], description="only if all of these are true too")

    model_config = ConfigDict(extra="forbid", populate_by_name=True, serialize_by_alias=True)
    _nulls = model_validator(mode="before")(classmethod(_no_nulls))


def _one_line(v: object) -> object:
    """These travel in shared links and end up in reports and firmware."""
    return re.sub(r"[\s\x00-\x1f\x7f-\x9f<>|`]+", " ", v).strip() if isinstance(v, str) else v


Name = Annotated[str, BeforeValidator(_one_line), Field(min_length=1, max_length=80)]


class OwnPart(Strict):
    """A part the user has or wants that isn't in our list. The numbers are theirs, and the result says so."""

    name: Name
    url: HttpUrl | None = None
    price_usd: Annotated[float, Field(ge=0)] = 0
    mass_g: Annotated[float, Field(ge=0)] = 0
    size_mm: tuple[Annotated[float, Field(gt=0, le=2000)], Annotated[float, Field(gt=0, le=2000)], Annotated[float, Field(gt=0, le=2000)]] = (30, 20, 10)
    v_min: Annotated[float, Field(gt=0, le=60)]
    v_max: Annotated[float, Field(gt=0, le=60)]
    ma: Annotated[float, Field(ge=0, le=50_000)] = Field(description="the most it draws")
    connects: Literal["power", "on_off", "motor", "output", "input", "pwm", "analog", "i2c", "uart", "spi"] = Field(
        description="power: only a supply. on_off: a load that needs a switch. motor: a load that turns both ways. output and input: one logic pin."
    )
    address: Annotated[int, Field(ge=1, le=127)] | None = None
    outside: bool = False

    @model_validator(mode="after")
    def _order(self) -> OwnPart:
        if self.v_max < self.v_min:
            raise ValueError(f"{self.name}: the highest voltage is below the lowest")
        return self

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.name.lower()).strip("_")[:40].rstrip("_") or "part"  # web/system.js does the same


class RequirementsSpec(Strict):
    vehicle_type: Vehicle
    environment: Literal["indoor", "outdoor", "mixed"] = "indoor"
    mission_tags: list[str] = []
    constraints: Constraints = Constraints()
    optimize: Literal["balanced", "cost", "endurance", "light"] = "balanced"
    fleet_size: Annotated[int, Field(ge=1, le=500)] = 1
    assumptions_made: list[str] = []
    clarifying_questions: Annotated[list[str], Field(max_length=3)] = []
    # Only for systems:
    functions: Annotated[list[Function], Field(max_length=64)] = []
    rules: Annotated[list[Rule], Field(max_length=24)] = []
    own_parts: Annotated[list[OwnPart], Field(max_length=24)] = []
    missing: Annotated[list[Name], Field(max_length=24)] = Field([], description="asked for, but no part we know does it")
    beyond: Name | None = Field(None, description="the machine asked for, when it is a kind we can't build, such as `a boat`. Leave it out otherwise")
    unread: Annotated[list[Name], Field(max_length=24)] = Field([], description="leave this out, the program fills it in")
    power: Literal["any", "battery", "plug", "solar"] = Field("any", description="solar: a battery that a panel keeps full")
    report_every_min: Annotated[float, Field(gt=0, le=1440)] | None = Field(None, description="sleeps in between if nothing else needs it awake")

    object: Wish | None = Field(None, description="only for `object`: a thing that is printed, sawn or put together, and its sizes")

    _nulls = model_validator(mode="before")(classmethod(_no_nulls))


# ----------------------------------------------------------------------- parts


class Source(Strict):
    """Where a number came from. `page`: read on the page itself. `search`: read through a search index,
    because the shop refuses scripted reads. `drawing`: read off a picture or a drawing. `made`: our own drawing.
    Only `page` quotes can be re-checked by `bonkbuild parts verify`."""

    url: HttpUrl
    method: Literal["page", "search", "drawing", "made", "yours"]
    quote: str
    fields: list[str]


class Supply(Strict):
    v_min: float
    v_max: float
    typ_ma: float
    peak_ma: float
    sleep_ma: float | None = Field(None, description="while the controller sleeps, if the maker says so")


class Rail(Strict):
    name: str
    v: float
    max_ma: float


class Uart(Strict):
    name: str
    rx: bool = True
    tx: bool = True
    default: str = ""
    port: str = Field("", description="Firmware's name for it, e.g. SERIAL4")
    reserved: str = Field("", description="Why it can't be used, if it can't")
    suits: str = Field("", description="What the maker's own wiring diagram plugs in here")
    rx_pin: str = ""
    tx_pin: str = ""


class I2cBus(Strict):
    name: str
    logic_v: float = 3.3
    sda: str = ""
    scl: str = ""


class Link(Strict):
    """A bus connection this part needs from the controller."""

    bus: Literal["uart", "i2c", "gpio", "spi", "adc", "pwm", "i2s"]
    role: str
    baud: int | None = None
    needs_tx: bool = Field(True, description="controller must transmit to the part")
    address: int | None = None
    more_addresses: list[int] = Field([], description="others it can be set to, with a jumper or a solder bridge")
    level: Literal["3v3", "follows_supply"] = "3v3"
    pins: list[str] = Field([], description="signal names on the part, where they need a pin each")


class Dims(Strict):
    l: float  # noqa: E741
    w: float
    h: float


class Pinout(Strict):
    """Where a module's pins are: mm from the middle of its board, seen from above, y up."""

    pins: list[tuple[str, float, float]]
    drill_mm: float = Field(description="0 when it is soldered flat by its edge pads")
    raised_mm: float = Field(0, description="gap between the board it sits on and its own underside")


class Plug(Strict):
    name: str
    type: str
    pins: list[str] = Field(description="in the maker's order; empty for a contact that isn't used")
    side: Literal["top", "bottom", ""] = ""


class Holes(Strict):
    """Threaded or clear holes for mounting: mm from the middle, x forward, y left."""

    d_mm: float
    at: list[tuple[float, float]]
    max_depth_mm: float | None = None


class Thrust(Strict):
    """Bench data as the maker published it: [thrust g, electrical W] per motor at test_v on a test_prop_mm prop."""

    test_v: float
    test_prop_mm: float
    points: Annotated[list[tuple[float, float]], Field(min_length=1)]


class FrameSpecs(Strict):
    wheelbase_mm: float
    ducted: bool
    prop_mm: float = Field(description="prop size the maker lists for this frame")
    motor_mount: str
    fc_mount_mm: float
    battery_slot_mm: float | None = None
    printed: bool = Field(False, description="drawn by bonkbuild/frame.py, not bought")
    blocked: float = Field(0.0, description="share of each prop disc the frame itself covers, where we know it")
    across_mm: float | None = Field(None, description="widest side, where hoops and props don't say it all")


class MotorSpecs(Strict):
    kv: int
    cells: list[int]
    mount: str
    shaft_mm: float
    max_current_a: float
    thrust: Thrust


class PropSpecs(Strict):
    diameter_mm: float
    blades: int
    shaft_mm: float


class FcSpecs(Strict):
    cells: list[int]
    esc_a: float
    esc_burst_a: float | None = None
    mount_mm: float
    battery_connector: str | None = None
    builtin_rx: str | None = None
    compass: bool = False
    frame_type: int = Field(12, description="ArduPilot FRAME_TYPE matching the motor order")
    pwm_outputs: int = 4
    wing: bool = Field(False, description="made for planes: no motor ESCs on the board")


class BatterySpecs(Strict):
    cells: int
    capacity_mah: float
    v_nom_cell: float
    chemistry: Literal["LiPo", "LiHV", "Li-ion", "NiMH"]
    max_a: float = Field(description="continuous rating as printed")
    connector: str | None = None


class SensorSpecs(Strict):
    max_range_m: float | None = None
    max_flow_mps_at_1m: float | None = None


class RadioSpecs(Strict):
    documented_firmware: str
    pins: dict[str, str] = {}


class PlatformSpecs(Strict):
    """A complete machine you buy whole. Published numbers are used as published."""

    auw_g: float
    footprint_mm: float
    guards: bool | None
    flight_time_min: float
    max_payload_g: float | None = None
    thrust_total_g: float | None = None
    slots: dict[str, int] = {}
    needs_battery: bool = False
    battery_cells: list[int] = []
    battery_connector: str | None = None
    ref_battery_wh: float | None = None
    rotor_span_mm: float
    prop_mm: float
    position_hold: bool = False
    ground: list[str] = []


class AddonSpecs(Strict):
    platforms: list[str]
    slot: str


class ChassisSpecs(Strict):
    drive: Literal["wheels", "tracks"]
    effective_radius_mm: float
    track_mm: float
    battery_cells: int
    battery_size: str
    motors: str | None = Field(None, description="gearmotor part id included in the kit")
    motor_mount: str
    deck_mm: tuple[float, float]


class GearmotorSpecs(Strict):
    test_v: float
    rpm: float
    no_load_a: float
    stall_a: float
    stall_nm: float
    mount: str
    max_nm: float | None = None


class DriverSpecs(Strict):
    cont_a: float
    peak_a: float
    logic_v_min: float
    logic_v_max: float


class McuSpecs(Strict):
    gpio: list[str]
    logic_v: float = 3.3
    power_pin: str = Field("VCC", description="where the 5 V supply goes in")


class RegulatorSpecs(Strict):
    out_v: float
    in_min: float
    in_max: float


class ArmLink(Strict):
    name: str
    length_mm: float
    mass_g: float


class ArmSpecs(Strict):
    links: list[ArmLink]
    base_height_mm: float
    joints: int
    servo_mount: str


class ServoSpecs(Strict):
    test_v: float
    stall_kgcm: float
    rated_kgcm: float
    no_load_a: float
    stall_a: float
    mount: str


class ServoBusSpecs(Strict):
    v_min: float
    v_max: float


class PsuSpecs(Strict):
    out_v: float
    out_a: float
    connector: str


class AirframeSpecs(Strict):
    wingspan_mm: float
    length_mm: float
    tow_min_g: float
    tow_max_g: float
    cells: list[int]
    esc_a: float
    motors: int
    stall_mps_max: float
    servos: int


class ReceiverSpecs(Strict):
    protocol: str


class Extra(Strict):
    """A part this one is useless without, such as the load cell of a load cell amplifier."""

    part: str
    wires: list[tuple[str, str]] = Field(description="(pin here, wire there)")
    signal: str = Field("", description="its pin that takes the controller's signal, when it sits in between")
    power: str = Field("", description="its supply pin, if it needs 3.3 V")


class Mount(Strict):
    """How a motor is held. Seen from the front, measured from the middle of its body. mount.py draws the bracket."""

    body_mm: tuple[float, float] = Field(description="its body across and up, with the shaft lying flat")
    cut_mm: tuple[float, float] = Field((0, 0), description="opening in the plate, for the body or for the collar around the shaft")
    cut_at: tuple[float, float] = (0, 0)
    round: bool = False
    holes: list[tuple[float, float]] = []
    hole_mm: float = 3.4
    slot_mm: float = Field(0, description="holes get this much longer, where makers differ")
    screws: str = Field("", description="what holds it, for the shopping list")
    straps: bool = Field(False, description="no screw holes: it lies in a trough with cable ties around it")
    long_mm: float = 0


class ModuleSpecs(Strict):
    """Anything the controller talks to directly."""

    place: Literal["inside", "lid", "outside"] = "inside"
    ratings: dict[str, float] = {}
    window_mm: tuple[float, float] | None = Field(None, description="opening it needs in the lid")
    extra: Extra | None = None
    logic_v: float = Field(3.3, description="what it puts on the controller's pins when it runs on its own supply")
    awake: bool = Field(False, description="has to stay on to do its job")
    warmup_s: float = Field(1, description="until the first good reading")
    leds: int = 0
    esphome: str = Field("", description="its block for the firmware. See esphome.py for the placeholders")
    esphome_for: dict[str, str] = Field({}, description="another block when it does exactly these jobs: names in order, joined with +")
    on: str | None = Field(None, description="the controller this is soldered to. It can't be bought alone")
    psram: bool = Field(False, description="needs a controller with extra memory")
    mount: Mount | None = None


class LoadSpecs(Strict):
    """Something that only wants power, through a switch or a motor driver."""

    drive: Literal["switch", "hbridge", "stepper"]
    ratings: dict[str, float] = {}
    v_nom: float
    inductive: bool = True
    place: Literal["inside", "lid", "outside"] = "outside"
    phase_a: float | None = Field(None, description="stepper motors only")
    mount: Mount | None = None


class StageSpecs(Strict):
    """A switch, a motor driver or a stepper driver between the controller and a load."""

    drive: Literal["switch", "hbridge", "stepper"]
    v_min: float
    v_max: float
    cont_a: float
    peak_a: float
    tie: list[tuple[str, str]] = Field([], description="pins that go to a fixed level: (pin, 3V3 or GND)")
    outs: list[str] = ["OUT +", "OUT −"]


class BatteryPort(Strict):
    pin: str
    connector: str
    charges: bool


class ControllerSpecs(Strict):
    gpio: list[str]
    adc: list[str]
    spi: dict[str, str]
    board: str = Field(description="ESPHome's name for it")
    supply_pin: str = Field(description="where 5 V goes in")
    battery: BatteryPort | None = None
    pass_a: float = Field(0.5, description="how much 5 V may go through it from its own USB socket")
    usb_mm: tuple[float, float, float] | None = Field(None, description="opening for its USB sockets: width, height, middle over the underside")
    gate: str | None = Field(None, description="a pin that cuts the power of the I2C socket")
    sleep_ma: float
    psram: Literal["quad", "octal"] | None = Field(None, description="extra memory, and how it is wired")
    place: Literal["inside", "lid"] = "inside"
    window_mm: tuple[float, float] | None = Field(None, description="opening in the lid, for a camera on the board")


class ConverterSpecs(Strict):
    out_v: float
    in_min: float
    in_max: float
    max_in_a: float | None = None
    max_out_a: float
    efficiency: float = 0.85


class PackSpecs(Strict):
    capacity_mah: float
    v_nom: float = 3.7
    v_min: float = 3.0
    v_max: float = 4.2
    max_a: float
    connector: str


class AccessorySpecs(Strict):
    place: Literal["inside", "lid", "outside"] = "inside"
    window_mm: tuple[float, float] | None = None


class PanelSpecs(Strict):
    """A solar panel. In full sun it gives this current, whatever the battery's voltage is."""

    peak_ma: float
    plug: str = Field(description="part that joins it to the charger")


class EmptySpecs(Strict):
    pass


SPEC_MODELS: dict[str, type[Strict]] = {
    "frame": FrameSpecs, "motor": MotorSpecs, "prop": PropSpecs, "fc": FcSpecs, "battery": BatterySpecs,
    "flow_sensor": SensorSpecs, "compass": SensorSpecs, "gnss": SensorSpecs, "range_sensor": SensorSpecs,
    "lidar": SensorSpecs, "radio": RadioSpecs, "receiver": ReceiverSpecs, "platform": PlatformSpecs,
    "addon": AddonSpecs, "ground": EmptySpecs, "chassis": ChassisSpecs, "gearmotor": GearmotorSpecs,
    "driver": DriverSpecs, "encoder": SensorSpecs, "mcu": McuSpecs, "regulator": RegulatorSpecs, "arm": ArmSpecs,
    "servo": ServoSpecs, "servo_bus": ServoBusSpecs, "psu": PsuSpecs, "airframe": AirframeSpecs,
    "module": ModuleSpecs, "load": LoadSpecs, "stage": StageSpecs, "controller": ControllerSpecs, "converter": ConverterSpecs,
    "pack": PackSpecs, "adapter": PsuSpecs, "accessory": AccessorySpecs, "panel": PanelSpecs,
}  # fmt: skip


class Part(Strict):
    id: Annotated[str, Field(pattern=r"^[a-z0-9_]+$")]
    category: str
    name: str
    manufacturer: str
    vendor_url: HttpUrl
    price_usd: Annotated[float, Field(ge=0)] | None
    pack_qty: Annotated[int, Field(ge=1)] = 1
    price_checked: str
    mass_g: Annotated[float, Field(ge=0)] | None = Field(description="per single item")
    dimensions_mm: Dims | None = None
    provides: list[str] = []
    firmware: list[str] = Field([], description="firmware this part is documented to work with")
    supply: Supply | None = None
    rails: list[Rail] = []
    uarts: list[Uart] = []
    i2c: list[I2cBus] = []
    links: list[Link] = []
    pinout: Pinout | None = None
    plugs: list[Plug] = []
    holes: Holes | None = None
    specs: dict[str, Any] = {}
    notes: list[str] = []
    assumed: dict[str, str] = Field({}, description="field -> why we had to fill it in ourselves")
    missing_fields: list[str] = []
    sources: Annotated[list[Source], Field(min_length=1)]

    @model_validator(mode="after")
    def _typed_specs(self) -> Part:
        if self.category not in SPEC_MODELS:
            raise ValueError(f"{self.id}: unknown category {self.category!r}")
        _ = self.s  # fails here, at load time, if the block is wrong
        return self

    @cached_property
    def s(self) -> Any:
        """The typed specs block."""
        return SPEC_MODELS[self.category].model_validate(self.specs)

    @property
    def unit_price(self) -> float | None:
        return None if self.price_usd is None else self.price_usd / self.pack_qty


# ---------------------------------------------------------------------- result


class Check(Strict):
    id: str
    group: Literal["mission", "mechanical", "electrical", "physics"]
    label: str
    status: Status
    detail: str
    value: float | None = None
    limit: float | None = None
    unit: str = ""
    requirement: str | None = Field(None, description="the user constraint this check enforces, if any")


class BomLine(Strict):
    part_id: str
    category: str
    name: str
    qty: int
    unit_price_usd: float | None
    line_usd: float | None = Field(description="this machine's share when packs hold several")
    pack_qty: int
    packs_for_fleet: int
    fleet_usd: float | None
    mass_g: float
    url: str
    source_quote: str
    source_method: str
    assumed: dict[str, str]
    shared: bool = Field(False, description="one per fleet, not per machine")


class Net(Strict):
    """One wire (or trace) between two pins."""

    net: str
    from_part: str
    from_pin: str
    to_part: str
    to_pin: str
    kind: Literal["power", "ground", "signal", "motor", "rf"]
    note: str = ""


class Solid(Strict):
    """A placed part: axis-aligned box or upright cylinder. mm, x forward, y left, z up."""

    part_id: str
    label: str
    shape: Literal["box", "cylinder", "duct", "rod"]
    size: tuple[float, float, float] = Field(description="box l,w,h; cylinder/duct d,d,h; rod length,d,d")
    pos: tuple[float, float, float]
    yaw_deg: float = 0
    pitch_deg: float = 0
    mass_g: float = 0
    collides: bool = True


class MadePart(Strict):
    """Something no shop sells, drawn for this machine by `bonkbuild design`."""

    id: str
    label: str
    process: Literal["3D print", "circuit board", "saw"]
    material: str
    mass_g: float
    how: list[str] = []
    listed: bool = Field(False, description="already in the parts list with its weight, like a printed frame")


class Relaxation(Strict):
    changes: dict[str, Any]
    text: str
    build_name: str


class ShownSize(Strict):
    id: str
    label: str
    value: float
    min: float | None
    max: float | None
    unit: str
    whole: bool
    why: str
    result: bool = Field(description="can't be set, it only tells something")
    set: bool = Field(description="the user gave it")
    follows: bool = Field(description="worked out from the others until the user sets it")
    picked: str = Field("", description="why the program took another than the usual one")


class ShownPiece(Strict):
    id: str
    label: str
    make: Literal["print", "cut", "saw", "buy", "board"]
    material: str
    n: int
    size: tuple[float, float, float] = Field(description="one of them, in mm, the way it is made")
    grams: float = Field(description="one of them")
    usd: float = Field(description="one of them: its material, or roughly what a shop asks")
    hours: float = Field(0, description="printing one of them")
    apart: bool = Field(False, description="not in or on the thing, so its weight and size don't count")
    note: str = ""
    url: str | None = None


class Shown(Strict):
    """What there is to say about a thing that isn't put together from the parts list."""

    drawn: bool = False
    new: bool = Field(description="an invention: not all of it is known to work")
    drawn: bool = Field(False, description="a language model drew it for this goal")
    about: str
    sizes: list[ShownSize]
    pieces: list[ShownPiece]
    buy: list[dict[str, Any]] = Field(description="screws, glue and the like: name, n, why. Without a price")
    open: list[dict[str, str]] = Field(description="what nobody has shown yet: what, test, kind")
    plan: list[dict[str, str]] = Field(description="prototypes on the way there: title, text, shows")
    concept: dict[str, Any] | None = Field(None, description="the ways that were weighed up, the chosen one and why")
    asks: list[dict[str, Any]] = Field([], description="each request: words, how, state (met, part, code, open, unmet, aim), and what an expert adds")
    sources: list[dict[str, Any]] = Field([], description="what was looked up: says, quote, url, uses, and the day its quote was found on the page")
    circuit: dict[str, Any] | None = Field(None, description="devices and wires")
    program: dict[str, Any] | None = Field(None, description="board, libs, how to use it, and whether it was compiled")
    saves: bool = Field(False, description="it has sizes that can be chosen for the lowest price or weight")
    tuned: dict[str, Any] | None = Field(None, description="what the search for better sizes changed")


class VerifiedBuild(Strict):
    status: Literal["FEASIBLE", "INFEASIBLE"]
    name: str
    key: list[str] = Field([], description="part ids; rebuilds exactly this machine")
    vehicle_type: Vehicle
    summary: str
    spec: RequirementsSpec
    bom: list[BomLine] = []
    physics: dict[str, float | None] = {}
    electrical_audit: dict[str, Any] = {}
    checks: list[Check] = []
    nets: list[Net] = []
    solids: list[Solid] = []
    made: list[MadePart] = []
    warnings: list[str] = []
    relaxations: list[Relaxation] = []
    firmware: str | None = None
    score: float = 0
    searched: int = Field(0, description="complete combinations evaluated")
    thing: Shown | None = Field(None, description="only for `object`")
