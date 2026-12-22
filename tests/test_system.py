"""Any small machine: what it must do goes in, parts, a circuit, a case and firmware come out."""

import re
from collections import Counter

import pytest
import yaml

from bonkbuild import case, esphome, mech
from bonkbuild import functions as fn
from bonkbuild.db import default_db
from bonkbuild.export import files
from bonkbuild.intake import parse_goal
from bonkbuild.looks import scene
from bonkbuild.report import verdict
from bonkbuild.schemas import Constraints, Function, OwnPart, RequirementsSpec, Rule
from bonkbuild.solver import solve
from bonkbuild.steps import steps
from bonkbuild.vehicles.system import again

DB = default_db()


def F(*names):
    return [Function(does=n[0], qty=n[1], needs=n[2] if len(n) > 2 else {}) if isinstance(n, tuple) else Function(does=n) for n in names]


def spec(*names, **kw):
    return RequirementsSpec(vehicle_type="system", functions=F(*names), **kw)


SYSTEMS = {
    "waterer": spec("soil", "pump", rules=[Rule(when="soil", is_="below", value=35, then="pump", seconds=8)], power="battery", report_every_min=60),
    "co2": spec("co2", "temperature", "screen", "lights", rules=[Rule(when="co2", is_="above", value=1200, then="lights")]),
    "lock": spec("keypad", "lock", "buzzer", rules=[Rule(when="keypad", then="lock", seconds=5), Rule(when="keypad", then="buzzer", seconds=1)]),
    "weather": spec("temperature", "humidity", "pressure", "lora", power="battery", report_every_min=15),
    "twelve": spec(("servo", 12)),
    "slider": spec(("step", 2), "button", "joystick"),
    "conveyor": spec(("spin", 1, {"kgcm": 5, "rpm": 60}), "distance", rules=[Rule(when="distance", is_="above", value=0.1, then="spin")]),
    "coop": spec(("push", 1, {"kg": 10, "mm": 200}), "light", rules=[Rule(when="light", is_="above", value=50, then="push")]),
    "dials": spec("knob", "lights", "joystick", ("servo", 2), rules=[Rule(when="knob", is_="sets", then="lights"), Rule(when="joystick", is_="sets", then="servo")]),
    "much": spec("color_screen", "lora", "position", "fan", "heater", "speaker", "hot", "relay", "weight", "dust", "voc", "light", "probe"),
    "own": spec("own:my_fan", "own:float_switch", "temperature", rules=[Rule(when="own:float_switch", then="own:my_fan")],
                own_parts=[OwnPart(name="My fan", v_min=10, v_max=13, ma=300, connects="on_off"), OwnPart(name="Float switch", v_min=3, v_max=5, ma=3, connects="input")]),
}  # fmt: skip


@pytest.fixture(scope="module")
def made():
    return {k: solve(s)[0] for k, s in SYSTEMS.items()}


@pytest.fixture(scope="module", params=list(SYSTEMS))
def one(request, made):
    return made[request.param]


def firmware(b):
    return esphome.firmware(again(b.spec, b.key, DB)[0], b.name)


class Loose(yaml.SafeLoader):
    """ESPHome's own tags. Doubled keys are an error there, so they are one here."""


def _map(loader, node):
    keys = [k.value for k, _ in node.value]
    assert len(keys) == len(set(keys)), f"twice: {[k for k, n in Counter(keys).items() if n > 1]}"
    return {loader.construct_object(k, True): loader.construct_object(v, True) for k, v in node.value}


Loose.add_constructor("!secret", lambda ld, n: f"secret:{n.value}")
Loose.add_constructor("!lambda", lambda ld, n: n.value)
Loose.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _map)


# -------------------------------------------------------------- everything that is true of each


def test_they_can_be_built(one):
    assert one.status == "FEASIBLE", [c.detail for c in one.checks if c.status in ("FAIL", "UNKNOWN")]
    assert verdict(one).startswith("This can be built.")


def test_every_function_has_a_bought_part(one):
    have = {k for x in one.bom for k in (fn.known(DB, one.spec).parts[x.part_id].provides)}
    assert {f.does for f in one.spec.functions} <= have


def test_no_controller_pin_does_two_jobs(one):
    pl, _ = again(one.spec, one.key, DB)
    pins = [p for u in pl.units if u.hub is None for p in u.pins.values() if p.startswith("GPIO")]
    shared = {p for b in pl.ctrl.i2c for p in (b.sda, b.scl)} | {
        p for u in pl.units for k, p in u.pins.items() if k in ("SCK", "MOSI", "MISO", "SCLK", "SDI", "SDO", "CLK", "LRC", "BCLK")
    }
    assert not [p for p, n in Counter(pins).items() if n > 1 and p not in shared]


def test_no_two_parts_answer_to_one_address(one):
    pl, _ = again(one.spec, one.key, DB)
    at = [(u.bus, u.addr) for u in pl.units if u.addr is not None]
    assert len(at) == len(set(at))


def test_every_part_gets_a_voltage_it_allows(one):
    pl, _ = again(one.spec, one.key, DB)
    for u in pl.units:
        if u.part.supply and u.rail:
            v = pl.volts[u.rail]
            assert u.part.supply.v_min - 0.01 <= v <= u.part.supply.v_max + 0.26, f"{u.part.name} on {v} V"


def test_the_supply_carries_its_loads(one):
    """Worked out again from the parts themselves: what the loads draw may not exceed what the supply gives."""
    pl, _ = again(one.spec, one.key, DB)
    watts = sum(pl.volts[u.rail] * u.part.supply.typ_ma / 1000 for u in pl.units if u.part.supply and u.rail and u.part.supply.typ_ma)
    gives = pl.main_a * pl.volts[pl.main]
    assert watts <= gives, f"{watts:.1f} W of {gives:.1f} W"


def test_nothing_overlaps_and_the_case_closes(one):
    assert mech.collisions(one.solids) == []
    _, c = again(one.spec, one.key, DB)
    weight = 0.0
    for ops in (case.body(c), case.lid(c)):
        v, f = case.mesh(ops)
        edges = Counter((t[i], t[(i + 1) % 3]) for t in f for i in range(3))
        assert max(edges.values()) == 1 and all((b, a) in edges for a, b in edges), "a hole in the mesh"
        vol = case.volume((v, f))
        assert vol > 0
        weight += vol * case.PLA
    assert c.mass_g == pytest.approx(weight, rel=0.12)


def test_the_case_opens_where_it_must(made):
    """Air for the air sensors, a window for the screen, and room for the USB plug at the height of its socket."""

    def cuts(b):
        c = again(b.spec, b.key, DB)[1]
        return c, [o for add, o in case.body(c) if not add], [o for add, o in case.lid(c) if not add]

    def slots(c, body):
        return [o for o in body if o[3] - o[0] < 3 and o[4] - o[1] == pytest.approx(case.WALL) and o[5] - o[2] > 5]

    for name in ("co2", "weather"):
        c, body, _ = cuts(made[name])
        assert len(slots(c, body)) >= 6, f"{name}: no air gets in"
    c, body, lid = cuts(made["lock"])
    assert not slots(c, body)
    assert any(o[3] - o[0] > 40 and o[4] - o[1] > 40 for o in lid), "no opening for the keys"
    for b in made.values():
        c, body, _ = cuts(b)
        for i in (i for i in c.items if i.port):
            usb = getattr(DB.parts[i.part_id].specs, "usb_mm", None)
            z = case.FLOOR + (usb[2] if usb else i.size[2] / 2)
            assert any(o[0] == pytest.approx(-c.inner[0] / 2 - case.WALL) and o[1] < i.y < o[4] and o[2] < z < o[5] and o[5] >= z + i.port[1] / 2 - 0.1 for o in body), (
                f"{b.name}: the plug can't reach the {i.label}"
            )


def test_everything_sits_inside_the_walls(one):
    _, c = again(one.spec, one.key, DB)
    for i in c.items:
        for at, half, room in ((i.x, i.plan[0] / 2, c.inner[0] / 2), (i.y, i.plan[1] / 2, c.inner[1] / 2)):
            assert abs(at) + half <= room + 0.01, i.label


def test_the_firmware_is_whole(one):
    out = firmware(one)
    doc = yaml.load(out["firmware.yaml"], Loose)
    secrets = yaml.safe_load(out["secrets.example.yaml"])
    assert set(re.findall(r"!secret (\w+)", out["firmware.yaml"])) == set(secrets)
    assert doc["ota"][0]["password"] == "secret:device_password" and "encryption" in doc["api"]
    if "web_server" in doc:
        assert doc["web_server"]["auth"]["password"] == "secret:device_password"
    ids = re.findall(r"(?m)^(?:  - |    )id: (\w+)", out["firmware.yaml"])
    assert len(ids) == len(set(ids)), [k for k, n in Counter(ids).items() if n > 1]
    assert out["firmware.yaml"].count("# Rule ") + len(re.findall(r'name: "Rule ', out["firmware.yaml"])) >= len(one.spec.rules)


def test_firmware_and_wiring_name_the_same_pins(one):
    wired = {p for n in one.nets for p in re.findall(r"GPIO\d+", f"{n.from_pin} {n.to_pin}")}
    coded = set(re.findall(r"GPIO\d+", re.sub(r"#.*", "", firmware(one)["firmware.yaml"])))
    own = {again(one.spec, one.key, DB)[0].ctrl.s.gate}  # a switch on the controller board itself
    assert coded - own <= wired, f"in the firmware but not wired: {coded - own - wired}"


def test_files_picture_and_steps(one):
    f = files(one, DB)
    assert {"firmware.yaml", "secrets.example.yaml", "case.stl", "lid.stl", "wiring.svg", "bom.csv"} <= f.keys()
    assert f["case.stl"].startswith("solid") and "robot.urdf" not in f
    sc = scene(one, DB)
    assert {"case", "lid"} <= {i["part"] for i in sc["items"]} and sc["view"]
    st = steps(one, DB)
    assert sum(len(s.wires) for s in st) == len(one.nets), "a wire nobody is told to connect"


# ------------------------------------------------------------------------------ the sharp edges


def test_a_lock_wants_its_code(made):
    out = firmware(made["lock"])
    doc = yaml.load(out["firmware.yaml"], Loose)
    assert "key_collector" in doc and "keypad_code" in out["firmware.yaml"]
    assert "keypad_code" in yaml.safe_load(out["secrets.example.yaml"])


def test_a_load_is_never_left_on_after_a_restart(made):
    doc = yaml.load(firmware(made["waterer"])["firmware.yaml"], Loose)
    assert [s["restore_mode"] for s in doc["switch"]] == ["ALWAYS_OFF"]


def test_a_switch_stays_within_its_makers_current(made):
    for b in made.values():
        for u in again(b.spec, b.key, DB)[0].units:
            if u.stage and u.part.supply and u.stage.category == "stage":
                assert u.part.supply.typ_ma / 1000 <= u.stage.s.cont_a, f"{u.part.name} on {u.stage.name}"


def test_mains_is_refused():
    b = solve(spec(("relay", 1, {"volts": 230}), "temperature"))[0]
    assert b.status == "INFEASIBLE" and any("never switch mains" in c.detail for c in b.checks)
    assert "firmware.yaml" not in files(b, DB)


def test_what_nobody_can_do_isnt_swept_aside():
    far = solve(spec(("distance", 1, {"max_m": 10})))[0]
    assert far.status == "INFEASIBLE" and far.relaxations[0].changes["functions"][0]["needs"]["max_m"] == 4.5
    fixed = solve(far.spec.model_copy(update={"functions": [Function(**f) for f in far.relaxations[0].changes["functions"]]}))[0]
    assert fixed.status == "FEASIBLE"
    assert solve(spec("teleport"))[0].status == "INFEASIBLE"
    odd = solve(spec(("co2", 1, {"zzz": 3})))[0]
    assert odd.status == "INFEASIBLE" and any(c.status == "UNKNOWN" for c in odd.checks)


def test_limits_count(made):
    price = made["co2"].physics["cost_usd"]
    assert solve(SYSTEMS["co2"].model_copy(update={"constraints": Constraints(max_budget_usd=price + 1)}))[0].status == "FEASIBLE"
    b = solve(SYSTEMS["co2"].model_copy(update={"constraints": Constraints(max_budget_usd=30)}))[0]
    assert b.status == "INFEASIBLE" and b.relaxations


def test_an_impossible_rule_is_named():
    b = solve(spec("buzzer", rules=[Rule(when="motion", then="buzzer")]))[0]
    assert any(c.id == "rules" and c.status == "WARN" and "People moving" in c.detail for c in b.checks)


def test_two_of_a_kind_get_two_addresses():
    b = solve(spec(("temperature", 2)))[0]
    addrs = {(u.bus, u.addr) for u in again(b.spec, b.key, DB)[0].units}
    assert b.status == "FEASIBLE" and len(addrs) == 2


def test_your_own_part_is_held_to_your_numbers():
    mine = OwnPart(name="Big pump", v_min=20, v_max=26, ma=500, connects="on_off")
    b = solve(spec("own:big_pump", own_parts=[mine]))[0]
    assert b.status == "INFEASIBLE" and any("20 to 26 V" in c.detail for c in b.checks)
    assert all(s.method == "yours" for s in fn.own_part(mine).sources)
    with pytest.raises(ValueError, match="highest voltage"):
        OwnPart(name="x", v_min=5, v_max=3, ma=1, connects="power")


@pytest.mark.parametrize("name", ['Fan"\n    lambda: evil();\n#', "Fan\\", "Fan\u2028x: y", "${keypad_code}", "Fan # {{ 1 }} ' `x`", "Fan\rboot: 1", "<id> <pin:IN> <name>"])
def test_a_part_name_cant_write_firmware(name):
    """Names travel in shared links, and people load the result onto hardware."""

    def shape(x):
        return {k: shape(v) for k, v in x.items()} if isinstance(x, dict) else [shape(v) for v in x] if isinstance(x, list) else type(x).__name__

    def doc(n):
        own = OwnPart(name=n, v_min=5, v_max=5, ma=100, connects="on_off")
        key = "own:" + own.slug
        b = solve(spec("button", key, own_parts=[own], rules=[Rule(when="button", then=key, seconds=2)]))[0]
        assert b.status == "FEASIBLE"
        text = firmware(b)["firmware.yaml"]
        assert "${" not in text and "evil();" not in re.sub(r'"[^"\n]*"|#.*', "", text)
        return yaml.load(text, Loose)

    assert shape(doc(name)) == shape(doc("Fan"))


def test_a_long_name_finds_its_part():
    own = OwnPart(name="A" * 39 + " pump", v_min=5, v_max=5, ma=100, connects="on_off")
    assert own.slug == "a" * 39 and solve(spec("own:" + "a" * 39, own_parts=[own]))[0].status == "FEASIBLE"


def test_a_name_cant_bring_markup_into_the_report():
    own = OwnPart(name="<img src=x>\n# Fan", v_min=5, v_max=5, ma=100, connects="on_off")
    b = solve(spec("own:" + own.slug, own_parts=[own], missing=["<script>x</script>\n# hi"]))[0]
    assert not [k for k, v in files(b, DB).items() if "<img" in v or "<script" in v]


def test_nothing_asked_nothing_built():
    b = solve(RequirementsSpec(vehicle_type="system"))[0]
    assert b.status == "INFEASIBLE" and not b.bom and "measure" in b.summary


def test_a_battery_that_sleeps_lasts_longer(made):
    awake = solve(spec("soil", "pump", power="battery"))[0]
    assert made["waterer"].physics["time_min"] > 5 * awake.physics["time_min"]


# --------------------------------------------------------------------------- plain sentences

SAID = [
    ("Water my tomato plants on the balcony when the soil is dry. Battery, and it should last a month.", {"soil": 1, "pump": 1}, [("soil", "below", 35, "pump")]),
    ("A CO2 monitor for my classroom that shows the value on a screen and lights up red above 1200 ppm", {"co2": 1, "screen": 1, "lights": 1}, [("co2", "above", 1200, "lights")]),
    ("Feed my cat at 7:00 and 18:30 every day", {"servo": 1}, [("clock", "on", 7, "servo"), ("clock", "on", 18.5, "servo")]),
    ("Turn on a fan when it gets hotter than 80 F", {"fan": 1, "temperature": 1}, [("temperature", "above", 26.7, "fan")]),
    ("A pan-tilt mount with two servos and a joystick", {"servo": 2, "joystick": 1}, [("joystick", "sets", None, "servo")]),
    ("Fish tank heater that keeps the water temperature at 25 °C", {"probe": 1, "heater": 1}, [("probe", "below", 25, "heater")]),
    ("Conveyor belt with 60 rpm and 5 kg cm that stops when something is closer than 10 cm", {"spin": 1, "distance": 1}, [("distance", "above", 0.1, "spin")]),
    ("A burglar alarm: motion sensor and siren", {"motion": 1, "speaker": 1}, [("motion", "on", None, "speaker")]),
    ("Remind me every 2 hours with a beep", {"buzzer": 1}, [("every", "on", 120, "buzzer")]),
    ("LED strip with 150 LEDs and motion sensor", {"lights": 1, "motion": 1}, [("motion", "on", None, "lights")]),
]  # fmt: skip


@pytest.mark.parametrize(("goal", "does", "rules"), SAID, ids=[g[:28] for g, *_ in SAID])
def test_sentences(goal, does, rules):
    s = parse_goal(goal)
    assert s.vehicle_type == "system" and {f.does: f.qty for f in s.functions} == does
    assert [(r.when, r.is_, r.value, r.then) for r in s.rules] == rules


def test_what_we_lack_is_said_up_front():
    s = parse_goal("a security camera with motion detection")
    assert s.missing == ["A camera"] and [f.does for f in s.functions] == ["motion"]
    assert verdict(solve(s)[0]).startswith("This can be built, but without a camera")


@pytest.mark.parametrize(
    "goal", ["a drone with a camera light", "a rover with wheels and motors", "robot arm that can lift 40 g", "a plane that flies 45 minutes"]
)
def test_vehicles_stay_vehicles(goal):
    assert parse_goal(goal).vehicle_type != "system"


# --------------------------------------------------------------------------------- the lists


def test_every_function_has_a_part_and_code():
    for k in fn.DOES:
        assert any(k in p.provides for c in ("module", "load") for p in DB.of(c)), f"nothing does {k}"
        b = solve(spec(k))[0]
        assert b.status == "FEASIBLE", (k, [c.detail for c in b.checks if c.status == "FAIL"])
        assert yaml.load(firmware(b)["firmware.yaml"], Loose)


def test_parts_that_need_each_other_exist():
    for p in DB.parts.values():
        for e in getattr(p.specs, "extra", None) or []:
            assert e.part in DB.parts, f"{p.id} wants {e.part}"
