"""Any small machine: what it must do goes in, parts, a circuit, a case and firmware come out."""

import math
import re
from collections import Counter

import pytest
import yaml

from bonkbuild import case, esphome, mech, mount
from bonkbuild import functions as fn
from bonkbuild.db import default_db
from bonkbuild.export import files
from bonkbuild.intake import parse_goal
from bonkbuild.looks import scene
from bonkbuild.report import rule_text, verdict
from bonkbuild.schemas import Also, Constraints, Function, OwnPart, RequirementsSpec, Rule
from bonkbuild.solver import solve
from bonkbuild.steps import steps
from bonkbuild.vehicles.system import again

DB = default_db()


def F(*names):
    return [Function(does=n[0], qty=n[1], needs=n[2] if len(n) > 2 else {}) if isinstance(n, tuple) else Function(does=n) for n in names]


def spec(*names, **kw):
    return RequirementsSpec(vehicle_type="system", functions=F(*names), **kw)


NIGHT = Also(when="clock", value=22, until=6)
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
    "door": spec("card", "finger", "remote", "lock", "buzzer", rules=[Rule(when="card", then="lock", seconds=4), Rule(when="finger", then="lock", seconds=4), Rule(when="remote", then="buzzer")]),
    "ears": spec("loud", "word", "music", "button", "lights", rules=[Rule(when="word", then="lights", seconds=60), Rule(when="loud", is_="above", value=80, then="lights"), Rule(when="button", then="music", seconds=600)]),
    "eye": spec("camera", "presence"),
    "gases": spec("co", "gas", "ph", "speaker", rules=[Rule(when="co", is_="above", value=30, then="speaker", seconds=3)]),
    "paper": spec("paper", "temperature", power="battery", report_every_min=30),
    "sun": spec("soil", "pump", rules=[Rule(when="soil", is_="below", value=35, then="pump", seconds=8, also=[NIGHT])], power="solar", report_every_min=60),
    "hall": spec("motion", "light", "lights", "buzzer", "door", rules=[Rule(when="motion", then="lights", seconds=60, also=[Also(when="light", is_="below", value=50)]),
                 Rule(when="door", then="buzzer", also=[Also(when="motion", is_="off"), NIGHT])]),
    "lid": spec(("servo", 1, {"kg": 0.3, "cm": 10}), "button", rules=[Rule(when="button", then="servo", seconds=2)]),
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
            usb = getattr(DB.parts[i.part_id].s, "usb_mm", None)
            z = (case.FLOOR if i.place == "inside" else c.z(i) - i.size[2] / 2) + (usb[2] if usb else i.size[2] / 2)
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
    pl = again(one.spec, one.key, DB)[0]
    there = " ".join(str(u.part.s.model_dump()) for u in pl.units if u.part.category == "module" and u.part.s.on)
    own = {pl.ctrl.s.gate, *re.findall(r"GPIO\d+", there)}  # a switch on the controller board itself, and the parts soldered to it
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
    assert b.status == "INFEASIBLE" and not b.bom and "Nobody has drawn that yet" in b.summary and "language model can draw it" in verdict(b)


def test_a_battery_that_sleeps_lasts_longer(made):
    awake = solve(spec("soil", "pump", power="battery"))[0]
    assert made["waterer"].physics["time_min"] > 5 * awake.physics["time_min"]


# --------------------------------------------------------------------------- plain sentences

SAID = [
    ("Water my tomato plants on the balcony when the soil is dry. Battery, and it should last a month.", {"soil": 1, "pump": 1}, [("soil", "below", 35, "pump")]),
    ("A CO2 monitor for my classroom that shows the value on a screen and lights up red above 1200 ppm", {"co2": 1, "screen": 1, "lights": 1}, [("co2", "above", 1200, "lights")]),
    ("Tell me when the CO2 in my classroom goes over 1200 ppm with a red light", {"co2": 1, "lights": 1}, [("co2", "above", 1200, "lights")]),
    ("Beep when PM2.5 is over 40", {"dust": 1, "buzzer": 1}, [("dust", "above", 40, "buzzer")]),
    ("Beep when the CO2 is high", {"co2": 1, "buzzer": 1}, [("co2", "above", 1000, "buzzer")]),
    ("Open the greenhouse window above 28 °C", {"push": 1, "temperature": 1}, [("temperature", "above", 28, "push")]),
    ("Turn the fan on above 30 C temperature", {"fan": 1, "temperature": 1}, [("temperature", "above", 30, "fan")]),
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
    s = parse_goal("a security camera with motion detection that records videos on a memory card")
    assert s.missing == ["A memory card", "Saving photos and films"] and {f.does for f in s.functions} == {"camera", "motion"}
    assert verdict(solve(s)[0]).startswith("This can be built, but without a memory card")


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
    need = [(p.id, p.s.extra.part) for p in DB.of("module") if p.s.extra]
    assert need and all(part in DB.parts for _, part in need), need


# ------------------------------------------------------------------------- a second condition


CONDITIONS = [
    ("Beep when the door opens after 22:00", ("door", "buzzer"), [("clock", "on", 22, 24)]),
    ("Turn on the light when someone walks by and it's dark", ("motion", "lights"), [("light", "below", 50, None)]),
    ("Water the plants when the soil is dry except between 10 and 18", ("soil", "pump"), [("clock", "on", 18, 10)]),
    ("Turn on the fan when it's hotter than 26 degrees unless the window is open", ("temperature", "fan"), [("door", "off", None, None)]),
    ("Turn on the fan when the temperature is between 20 and 30 degrees", ("temperature", "fan"), [("temperature", "below", 30, None)]),
    ("Heat when it is below 5 degrees and nobody is in the room", ("temperature", "heater"), [("presence", "off", None, None)]),
]  # fmt: skip


@pytest.mark.parametrize(("goal", "what", "also"), CONDITIONS, ids=[g[:30] for g, *_ in CONDITIONS])
def test_sentences_with_two_conditions(goal, what, also):
    (r,) = parse_goal(goal).rules
    assert (r.when, r.then) == what and [(a.when, a.is_, a.value, a.until) for a in r.also] == also


def test_the_firmware_checks_the_second_condition(made):
    text = firmware(made["hall"])["firmware.yaml"]
    assert "< 50.0f" in text and ">= 1320 ||" in text and "< 360" in text
    assert "and only if" in rule_text(made["hall"].spec, made["hall"].spec.rules[0]) and "between 22:00 and 6:00" in rule_text(made["hall"].spec, made["hall"].spec.rules[1])
    assert "sntp" in text, "a time of day needs a clock"
    says = {k: next(c.detail for c in made[k].checks if c.id == "rules") for k in ("hall", "lid")}
    assert "over Wi-Fi" in says["hall"] and "without Wi-Fi" in says["lid"]


def test_every_time_of_day_sits_under_one_clock():
    """ESPHome refuses a second one with another name."""
    b = solve(spec("servo", rules=[Rule(when="clock", value=7, then="servo", seconds=2), Rule(when="clock", value=18.5, then="servo", seconds=2, also=[Also(when="clock", value=8, until=20)])]))[0]
    (clock,) = yaml.load(firmware(b)["firmware.yaml"], Loose)["time"]
    assert [(t["hours"], t["minutes"]) for t in clock["on_time"]] == [(7, 0), (18, 30)]


def test_long_names_stay_within_what_esphome_takes():
    s = spec("own:f", "door", "temperature", "humidity", own_parts=[OwnPart(name="ф" * 80, v_min=4, v_max=6, ma=100, connects="on_off")])
    s.functions[0].does = "own:" + s.own_parts[0].slug
    s.rules = [Rule(when="door", then=s.functions[0].does, also=[Also(when="temperature", is_="above", value=26.5), Also(when="humidity", is_="below", value=80), NIGHT])]
    names = re.findall(r'name: "([^"]*)"', firmware(solve(s)[0])["firmware.yaml"])
    assert any(n.endswith("…") for n in names) and max(len(n.encode()) for n in names) <= 120


def test_until_midnight_ends_at_midnight():
    b = solve(spec("door", "buzzer", rules=[Rule(when="door", then="buzzer", also=[Also(when="clock", value=22, until=24)])]))[0]
    text = firmware(b)["firmware.yaml"]
    assert ">= 1320 && " in text and "< 1440" in text


def test_a_condition_that_cant_be_checked_is_named():
    for a, why in ((Also(when="soil", is_="below", value=30), "isn't on the list"), (Also(when="clock", value=8), "a start and an end"), (Also(when="door", is_="above", value=3), "yes or no")):
        b = solve(spec("door", "button", "lights", rules=[Rule(when="button", then="lights", also=[a])]))[0]
        c = next(c for c in b.checks if c.id == "rules")
        assert c.status == "WARN" and why in c.detail


# ------------------------------------------------------------------------- sun, camera, brackets


def test_a_panel_keeps_the_battery_full(made):
    b = made["sun"]
    kinds = {DB[i.part_id].category for i in b.bom if i.part_id in DB.parts}
    assert {"panel", "pack"} <= kinds, kinds
    c = next(c for c in b.checks if c.id == "time")
    assert c.value <= c.limit and c.unit == "h of sun"
    nets = {(n.from_part, n.to_part) for n in b.nets}
    assert any("bq24074" in a + z for a, z in nets)


def test_the_camera_board_is_only_picked_for_its_camera(made):
    assert "seeed_xiao_s3_sense" in made["eye"].key
    assert all("seeed_xiao_s3_sense" not in made[k].key for k in ("waterer", "co2", "sun", "paper"))


def test_the_camera_page_stays_off_until_its_owner_turns_it_on(made):
    text = firmware(made["eye"])["firmware.yaml"]
    assert "esp32_camera_web_server" not in yaml.load(text, Loose) and "#" in next(x for x in text.splitlines() if "esp32_camera_web_server" in x)


def test_a_heavy_lid_gets_a_servo_that_can_lift_it(made):
    by = {c.id: c for c in made["lid"].checks}
    assert by["pull_servo"].status == "PASS" and "feetech_fs5115m" in made["lid"].key
    heavy = solve(spec(("servo", 1, {"kg": 3, "cm": 30})))[0]
    c = next(c for c in heavy.checks if c.id == "pull_servo")
    assert heavy.status == "INFEASIBLE" and c.status == "FAIL" and c.value * 30 * fn.SPARE <= 4.6
    easier = heavy.relaxations[0]
    assert solve(spec(("servo", 1, easier.changes["functions"][0]["needs"])))[0].status == "FEASIBLE"
    half = next(c for c in solve(spec(("servo", 1, {"kg": 0.3})))[0].checks if c.id == "pull_servo")
    assert half.status == "WARN" and "how far" in half.detail


MOUNTED = [p for c in ("module", "load") for p in DB.of(c) if p.s.mount]


def closed(ops):
    v, f = case.mesh(ops)
    edges = Counter((a, b) for t in f for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])))
    return all(edges[(b, a)] == n == 1 for (a, b), n in edges.items())


@pytest.mark.parametrize("p", MOUNTED, ids=[p.id for p in MOUNTED])
def test_brackets_hold_their_motor(p):
    m, ops = p.s.mount, mount.bracket(p.s.mount)
    assert closed(ops) and max(mount.size(ops)) < 150 and mount.stress_mpa(m, p.s.ratings["kgcm"]) < mount.LAYERS_MPA
    if m.straps:
        return

    def solid(x, y, z):
        return [add for add, b in ops if b[0] < x < b[3] and b[1] < y < b[4] and b[2] < z < b[5]][-1:] == [True]

    foot = min(b[1] for add, b in ops if not add and b[2] == 0 and b[5] == mount.PLATE)  # the lowest opening in the plate
    assert foot > mount.BASE, "a hole runs into the foot"
    mid = mount.BASE + 1.5 + max([m.body_mm[1] / 2] + [m.hole_mm / 2 + 2 - y for _, y in m.holes])
    for x, y in m.holes:
        assert not solid(x, mid + y, 2.01) and all(solid(x + s * ((m.hole_mm + m.slot_mm) / 2 + 0.7), mid + y, 2.01) for s in (-1, 1)), "a screw needs a hole with a rim"
        assert not any(add and b[2] == 0 and b[5] > mount.PLATE and b[0] < x < b[3] and b[1] < mid + y < b[4] for add, b in ops), "a wall stands behind the screw"
    w, h = m.body_mm
    for x in (-w / 2 + 0.1, 0, w / 2 - 0.1):
        for y in (-h / 2 + 0.1, 0, h / 2 - 0.1):
            assert not solid(x, mid + y, 12.01), "the motor doesn't fit behind the plate"


def test_the_hinge_turns_all_the_way():
    ops = mount.hinge()
    assert closed(ops)
    pin = 4.0
    halves = [[(add, tuple(q - at * (k % 3 == 0) for k, q in enumerate(b))) for add, b in ops if (b[0] + b[3]) / 2 * at > 0 or b[0] < at < b[3]] for at in (-20.0, 20.0)]

    def inside(half, x, y, z):
        return [add for add, b in half if b[0] < x < b[3] and b[1] < y < b[4] and b[2] < z < b[5]][-1:] == [True]

    for deg in range(0, 181, 15):  # 0 is flat, 180 is shut
        c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
        for x in [k * 0.73 - 5 for k in range(48)]:
            for y in (-17, -12, -6.5, -5.5, 0, 5.5, 6.5, 12, 17):
                for z in (0.1, 1.5, 2.9, 5, 7.9):
                    if inside(halves[1], x, y, z):
                        u, w = x * c - (z - pin) * s, x * s + (z - pin) * c + pin
                        assert not inside(halves[0], u, y, w), f"they collide at {deg} degrees"


def test_print_files_come_with_the_motor(made):
    names = set(files(made["lid"]))
    assert {"mount_feetech_fs5115m.stl", "hinge.stl", "case.stl"} <= names
    assert not any(n.startswith(("mount_", "hinge")) for n in files(made["co2"]))


# --------------------------------------------------------------------- after switching on


def rules_of(b):
    return {x["id"]: x for x in yaml.load(firmware(b)["firmware.yaml"], Loose)["binary_sensor"] if str(x.get("id", "")).startswith("rule_")}


def test_a_rule_counts_what_is_already_true_when_it_starts(made):
    """ESPHome skips on_press for the first state after it starts, unless it is told not to. Every sleep ends with a start."""
    assert rules_of(made["waterer"])["rule_1"]["trigger_on_initial_state"] is True
    assert rules_of(made["co2"])["rule_1"]["trigger_on_initial_state"] is True
    assert rules_of(made["coop"])["rule_1"]["trigger_on_initial_state"] is True


def test_a_power_cut_is_no_visitor(made):
    """A short thing that follows from somebody doing something isn't done because the power came back."""
    assert all("trigger_on_initial_state" not in x for x in rules_of(made["lock"]).values())


def test_what_a_rule_holds_on_keeps_it_awake():
    warm = solve(spec("temperature", "fan", rules=[Rule(when="temperature", is_="above", value=28, then="fan")], power="battery", report_every_min=30))[0]
    assert "deep_sleep" not in firmware(warm)["firmware.yaml"]
    assert "can't sleep" in next(c.detail for c in warm.checks if c.id == "time")
    window = solve(spec("temperature", "push", rules=[Rule(when="temperature", is_="above", value=28, then="push")], power="battery", report_every_min=30))[0]
    assert "deep_sleep" in firmware(window)["firmware.yaml"]  # stays where it is without power


# ----------------------------------------------------------------- what a battery lasts


def told(goal):
    b = solve(parse_goal(goal))[0]
    return b, firmware(b)["firmware.yaml"], next(c.detail for c in b.checks if c.id == "time")


def ma(text):
    return float(re.search(r"About ([\d.]+) mA", text)[1])


def test_a_door_wakes_it():
    b, text, how = told("A mailbox sensor that tells me when mail arrives, battery for a year")
    y = yaml.load(text, Loose)
    pin = y["deep_sleep"]["wakeup_pin"]
    door = next(x for x in y["binary_sensor"] if x["platform"] == "gpio")["pin"]
    assert y["deep_sleep"]["wakeup_pin_mode"] == "INVERT_WAKEUP" and pin["mode"] == door["mode"] == "INPUT_PULLUP"  # it also wakes when the door closes
    assert pin["number"] == door["number"] and int(pin["number"][4:]) <= 21 and pin["allow_other_uses"] and door["allow_other_uses"]
    assert y["deep_sleep"]["sleep_duration"] == "720min" and "seen = seen ||" in text
    assert b.status == "FEASIBLE" and ma(how) < 1 and "20 times a day" in how


def test_something_that_moves_wakes_it():
    b, text, how = told("A lamp that lights up for 60 seconds when someone walks by, on a battery")
    assert yaml.load(text, Loose)["deep_sleep"]["wakeup_pin_mode"] == "KEEP_AWAKE" and "deep_sleep.prevent" in text
    assert rules_of(b)["rule_1"]["trigger_on_initial_state"] is True
    assert 7 < ma(how) < 30  # dark LEDs still draw something


@pytest.mark.parametrize("goal", [
    "A battery alarm with a button and a door sensor", "a battery door sensor with a relay", "A lamp that turns on when someone walks by at night, on a battery",
    "a battery lamp", "a battery fan",
])  # fmt: skip
def test_what_has_to_be_reachable_doesnt_sleep(goal):
    _, text, how = told(goal)
    assert "deep_sleep" not in text and "can't sleep" in how


def test_a_timer_sleeps_until_its_time():
    _, text, how = told("Water the plants every 12 hours for 30 seconds, on a battery")
    assert yaml.load(text, Loose)["deep_sleep"]["sleep_duration"] == "720min" and ma(how) < 7


def test_a_dose_counts_in_full():
    short, long = (ma(told(f"Water my plants for {s} seconds when the soil is dry, on a battery")[2]) for s in (5, 60))
    assert long > short + 3


def test_the_radio_tells_that_the_door_was_opened():
    _, text, _ = told("A mailbox sensor with a LoRa radio, on a battery")
    assert "deep_sleep" in text and '_door_seen).state ? " door=1" : " door=0"' in text


@pytest.mark.parametrize(("goal", "when", "way", "value"), [
    ("a thermostat for my boiler", "temperature", "below", 20), ("a thermostat for my terrarium at 28 °C", "temperature", "below", 28),
    ("a fridge thermostat", "probe", "above", 5), ("a thermostat that keeps my room at 68 F", "temperature", "below", 20)])
def test_a_thermostat_switches_something(goal, when, way, value):
    """It used to be a thermometer: it measured and did nothing."""
    s = parse_goal(goal)
    assert [(r.when, r.is_, r.value, r.then) for r in s.rules] == [(when, way, value, "relay")] and not s.unread
    assert any("For mains buy" in x for x in s.assumptions_made)
    p = solve(s, DB)[0]
    assert not [c for c in p.checks if c.status == "FAIL"], [c.detail for c in p.checks if c.status == "FAIL"]


def test_a_thermostat_that_names_its_heater_gets_no_second_switch():
    assert [f.does for f in parse_goal("a thermostat that switches a heating pad").functions] == ["temperature", "heater"]
