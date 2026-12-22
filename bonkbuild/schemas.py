"""Shared contracts. The single source of truth between intake, solver, exporters and UI.

Two families:
  * what the user wants  -> RequirementsSpec / Constraints
  * what a part is       -> Part (one YAML file in parts_db/) with a typed `specs` block per category
and one result: VerifiedBuild, which every report, file and screen is rendered from.
"""

from __future__ import annotations

from functools import cached_property
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, model_validator

Vehicle = Literal["multirotor", "rover", "fixed_wing", "manipulator"]
Localization = Literal["optical_flow", "tof", "uwb", "gps", "mocap", "vio", "lidar"]
Comms = Literal["esp_now", "wifi", "elrs", "mavlink", "ros2_dds"]
Status = Literal["PASS", "WARN", "FAIL", "UNKNOWN"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- requirements


class Constraints(Strict):
    """Limits a build must meet. None means "no limit"; the solver never invents one."""

    max_budget_usd: Annotated[float, Field(gt=0)] | None = None
    max_footprint_mm: Annotated[float, Field(gt=0)] | None = None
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


class RequirementsSpec(Strict):
    vehicle_type: Vehicle
    environment: Literal["indoor", "outdoor", "mixed"] = "indoor"
    mission_tags: list[str] = []
    constraints: Constraints = Constraints()
    optimize: Literal["balanced", "cost", "endurance", "light"] = "balanced"
    fleet_size: Annotated[int, Field(ge=1, le=500)] = 1
    assumptions_made: list[str] = []
    clarifying_questions: Annotated[list[str], Field(max_length=3)] = []


# ----------------------------------------------------------------------- parts


class Source(Strict):
    """Where a number came from. `page`: read on the page itself. `search`: read through a search index,
    because the shop refuses scripted reads. `drawing`: read off a picture or a drawing. `made`: our own drawing.
    Only `page` quotes can be re-checked by `bonkbuild parts verify`."""

    url: HttpUrl
    method: Literal["page", "search", "drawing", "made"]
    quote: str
    fields: list[str]


class Supply(Strict):
    v_min: float
    v_max: float
    typ_ma: float
    peak_ma: float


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

    bus: Literal["uart", "i2c", "gpio"]
    role: str
    baud: int | None = None
    needs_tx: bool = Field(True, description="controller must transmit to the part")
    address: int | None = None
    level: Literal["3v3", "follows_supply"] = "3v3"
    pins: list[str] = Field([], description="gpio only: signal names on the part")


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


class EmptySpecs(Strict):
    pass


SPEC_MODELS: dict[str, type[Strict]] = {
    "frame": FrameSpecs, "motor": MotorSpecs, "prop": PropSpecs, "fc": FcSpecs, "battery": BatterySpecs,
    "flow_sensor": SensorSpecs, "compass": SensorSpecs, "gnss": SensorSpecs, "range_sensor": SensorSpecs,
    "lidar": SensorSpecs, "radio": RadioSpecs, "receiver": ReceiverSpecs, "platform": PlatformSpecs,
    "addon": AddonSpecs, "ground": EmptySpecs, "chassis": ChassisSpecs, "gearmotor": GearmotorSpecs,
    "driver": DriverSpecs, "encoder": SensorSpecs, "mcu": McuSpecs, "regulator": RegulatorSpecs, "arm": ArmSpecs,
    "servo": ServoSpecs, "servo_bus": ServoBusSpecs, "psu": PsuSpecs, "airframe": AirframeSpecs,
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
    process: Literal["3D print", "circuit board"]
    material: str
    mass_g: float
    how: list[str] = []
    listed: bool = Field(False, description="already in the parts list with its weight, like a printed frame")


class Relaxation(Strict):
    changes: dict[str, Any]
    text: str
    build_name: str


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
