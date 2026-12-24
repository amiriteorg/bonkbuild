"""Research, the circuit, its program and better sizes, for something new. Code has to catch what a model gets wrong in each."""

import re

import pytest

from bonkbuild import invent, program, proof
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.solver import solve
from bonkbuild.things import circuit
from bonkbuild.things.model import Aim, Ask, Circuit, Program, Source, Thing, Wish
from bonkbuild.things.tune import tune


def pin(name, does, low=None, high=None, ma=None, gpio=None):
    return {k: v for k, v in {"name": name, "does": does, "low": low, "high": high, "ma": ma, "gpio": gpio}.items() if v is not None}


GND = pin("GND", "ground")
CAR = {
    "controller": "mcu",
    "board": "seeed_xiao_esp32s3",
    "devices": [
        {"id": "bat", "label": "Battery 2S", "pins": [pin("+", "power_out", 6, 8.4, 5000), pin("-", "ground")]},
        {"id": "fuse", "label": "Fuse", "value": "3 A", "pins": [pin("1", "passive"), pin("2", "passive")], "through": [["1", "2"]]},
        {"id": "sw", "label": "Switch", "pins": [pin("1", "passive"), pin("2", "passive")], "through": [["1", "2"]]},
        {"id": "buck", "label": "5 V regulator", "pins": [pin("VIN", "power_in", 5.5, 30, 1000), pin("VOUT", "power_out", 4.9, 5.1, 1000), GND]},
        {"id": "mcu", "label": "XIAO ESP32S3", "pins": [
            pin("5V", "power_in", 4.5, 5.5, 300), pin("3V3", "power_out", 3.25, 3.35, 500), GND, pin("D4", "io", high=3.3, gpio=5), pin("D5", "io", high=3.3, gpio=6),
            pin("D0", "out", high=3.3, gpio=1), pin("D1", "out", high=3.3, gpio=2)]},
        {"id": "imu", "label": "Motion sensor", "address": "0x68", "pins": [pin("VCC", "power_in", 3, 5, 10), GND, pin("SDA", "io", high=3.3), pin("SCL", "in", high=3.6)]},
        {"id": "drv", "label": "Motor driver", "pins": [pin("VM", "power_in", 4.5, 10, 1600), pin("VCC", "power_in", 2.7, 5.5, 2), GND, pin("AIN1", "in", high=5.5), pin("AIN2", "in", high=5.5), pin("AO1", "out", high=8.4), pin("AO2", "out", high=8.4)]},
        {"id": "motor", "label": "Motor", "pins": [pin("+", "passive"), pin("-", "passive")]},
    ],
    "wires": [
        {"id": "BAT", "pins": ["bat.+", "fuse.1"]}, {"id": "FUSED", "pins": ["fuse.2", "sw.1"]}, {"id": "VBAT", "pins": ["sw.2", "buck.VIN", "drv.VM"]},
        {"id": "V5", "pins": ["buck.VOUT", "mcu.5V"]}, {"id": "V3V3", "pins": ["mcu.3V3", "imu.VCC", "drv.VCC"]},
        {"id": "GND", "pins": ["bat.-", "buck.GND", "mcu.GND", "imu.GND", "drv.GND"]},
        {"id": "SDA", "pins": ["mcu.D4", "imu.SDA"]}, {"id": "SCL", "pins": ["mcu.D5", "imu.SCL"]},
        {"id": "MOTOR_A", "pins": ["mcu.D0", "drv.AIN1"]}, {"id": "MOTOR_B", "pins": ["mcu.D1", "drv.AIN2"]},
        {"id": "M1", "pins": ["drv.AO1", "motor.+"]}, {"id": "M2", "pins": ["drv.AO2", "motor.-"]},
    ],
}  # fmt: skip
SKETCH = """#include <Arduino.h>
#include <Wire.h>
#include "pins.h"
void setup() {
  pinMode(pin::MOTOR_A, OUTPUT);
  pinMode(pin::MOTOR_B, OUTPUT);
  Wire.begin(pin::SDA, pin::SCL);
}
void loop() { digitalWrite(pin::MOTOR_A, millis() / 1000 % 2); }
"""
BOX = {
    "name": "Tray",
    "sizes": [
        {"id": "w", "label": "Wide", "value": 80, "min": 40, "max": 120},
        {"id": "t", "label": "Wall", "value": 6, "min": 1.6, "max": 8, "tune": True},
        {"id": "base", "label": "Base", "value": 1.6, "min": 1.6, "max": 8, "tune": True},
    ],
    "pieces": [{"id": "body", "label": "Body", "shapes": [{"kind": "box", "size": ["w", 60, 30]}, {"do": "cut", "kind": "box", "size": ["w - 2 * t", "60 - 2 * t", 31], "at": [0, 0, "base"]}]}],
    "goals": [{"label": "Room inside", "value": "(w - 2 * t) * (60 - 2 * t) * (30 - base) / 1000", "at_least": 80, "unit": "ml", "why": "You asked for 80 ml."}],
}  # fmt: skip


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("BONKBUILD_HOME", str(tmp_path))
    return tmp_path


def changed(**kw):
    """The circuit with some devices or wires changed: `imu__address`, `wire_SDA`."""
    import copy

    c = copy.deepcopy(CAR)
    for k, v in kw.items():
        if k.startswith("wire_"):
            next(w for w in c["wires"] if w["id"] == k[5:])["pins"] = v
        elif "__" in k:
            dev, name = k.split("__")
            d = next(d for d in c["devices"] if d["id"] == dev)
            if isinstance(v, dict) and "name" in v:
                d["pins"] = [v if p["name"] == name or p["name"] == v["name"] else p for p in d["pins"]]
            else:
                d[name] = v
        else:
            c[k] = v
    return circuit.look(Circuit.model_validate(c))


def test_large_currents_are_said_in_amps():
    from bonkbuild.things.circuit import _a

    assert _a(63631, 225000) == "63.6 of 225 A" and _a(760, 1000) == "760 of 1000 mA"


def test_a_circuit_that_works():
    r = changed()
    assert r.wrong == [], r.wrong
    said = {c.id: c.detail for c in r.checks}
    assert r.volts["VBAT"] == (6, 8.4)  # through the fuse and the switch
    # 312 mA at 5 V for the controller and what hangs on its 3.3 V, and less than the regulator's own limit counts as that limit
    assert "Battery 2S: 2600 of 5000 mA" in said["wire_amps"] and "XIAO ESP32S3: 12 of 500 mA" in said["wire_amps"]


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ({"wire_SDA": ["mcu.D4", "imu.DATA"]}, "`imu` has no pin `DATA`"),
        ({"wire_SCL": ["mcu.D5", "imu.SCL", "mcu.D4"]}, "`mcu.D4` is on `SDA` and on `SCL`"),
        ({"imu__VCC": pin("VCC", "power_in", 1.7, 2, 10)}, "takes 1.7 to 2 V"),
        ({"bat__+": pin("+", "power_out", 6, 8.4, 2000)}, "needs 2600 mA. Battery 2S gives 2000 mA"),
        ({"sw__through": []}, "Nothing supplies `VBAT`"),
        ({"motor__through": [["+", "-"]], "wire_M1": ["motor.+", "drv.AO1"], "wire_VBAT": ["sw.2", "buck.VIN"]}, "Motor driver, VM"),
        ({"imu__SCL": pin("SCL", "in", high=2)}, "`SCL` reaches 3.3 V"),
        ({"mcu__D0": pin("D0", "out", high=3.3, gpio=12)}, "has no free GPIO 12"),
        ({"mcu__D0": pin("D0", "out", high=3.3, gpio=2)}, "GPIO 2 is used twice"),
        ({"board": "esp8266"}, "`board` has to be one of"),
        ({"wire_GND": ["bat.-", "buck.GND", "mcu.GND", "imu.GND"]}, "Not connected: Motor driver, GND"),
    ],
)
def test_a_circuit_that_doesnt(change, says):
    r = changed(**change)
    assert any(says in w for w in r.wrong), r.wrong


def test_a_battery_shorted_by_a_wrong_through_is_found():
    c = Circuit.model_validate({"devices": [
        {"id": "bat", "label": "Battery", "pins": [pin("+", "power_out", 3, 4.2, 1000), pin("-", "ground")]},
        {"id": "led", "label": "Lamp", "pins": [pin("a", "passive"), pin("k", "passive")], "through": [["a", "k"]]}],
        "wires": [{"id": "P", "pins": ["bat.+", "led.a"]}, {"id": "GND", "pins": ["led.k", "bat.-"]}]})  # fmt: skip
    assert any("reaches ground" in w for w in circuit.look(c).wrong)


def test_two_parts_with_the_same_address():
    c = {**CAR, "devices": [*CAR["devices"], {"id": "imu2", "label": "Second sensor", "address": "0x68", "pins": [pin("VCC", "power_in", 3, 5, 10), GND, pin("SDA", "io", high=3.3), pin("SCL", "in", high=3.6)]}],
         "wires": [{**w, "pins": [*w["pins"], f"imu2.{ {'V3V3': 'VCC'}.get(w['id'], w['id']) }"]} if w["id"] in ("SDA", "SCL", "GND", "V3V3") else w for w in CAR["wires"]]}  # fmt: skip
    assert any("both answer at 0x68" in w for w in circuit.look(Circuit.model_validate(c)).wrong)


def test_what_hovers_gets_a_flight_controller_that_is_sold():
    """A tricopter came with a flight program of our own, which took its thrust away after four minutes."""
    def c(*names, controller="MCU"):
        return Circuit.model_validate({"controller": controller, "board": "esp32dev" if controller else None, "wires": [],
                                       "devices": [{"id": id, "label": label, "pins": [{"name": "A", "does": "passive"}]} for id, label in names]})  # fmt: skip

    three = [(f"M{i}", f"Motor {i} 2306") for i in range(3)]
    assert "Betaflight" in invent.unflown(c(("MCU", "ESP32 DevKit, flight controller"), *three))
    assert not invent.unflown(c(("FC", "iFlight BLITZ F7 flight controller"), *three, controller=None))
    assert not invent.unflown(c(("MCU", "ESP32 DevKit"), ("SERVO", "9 g servo motor"), three[0]))  # a plane with one motor glides


def test_the_files_of_a_circuit():
    c = Circuit.model_validate(CAR)
    h, svg, sch = circuit.pins_h(c), circuit.drawing(c, "Car <1>"), circuit.schematic(c, "Car")
    assert "constexpr int SDA = 5;  // to Motion sensor SDA" in h and "MOTOR_A = 1" in h
    assert "Car &lt;1&gt;" in svg and svg.count("<rect") == 9
    assert sch.count("(") == sch.count(")") and sch.count('(global_label "GND"') == 5 and "PWR_FLAG" in sch
    assert "board = seeed_xiao_esp32s3" in circuit.platformio(c, []) and "drv" not in circuit.wiring_csv(c)


def test_a_program_that_doesnt_fit_its_circuit():
    c = Circuit.model_validate(CAR)
    says = lambda main, **kw: " ".join(program.wrong(c, Program(main=main, **kw)))  # noqa: E731
    assert says(SKETCH) == ""
    assert "Use the constant" in says(SKETCH.replace("pinMode(pin::MOTOR_A", "pinMode(4"))
    assert "never uses it" in says(SKETCH.replace("  pinMode(pin::MOTOR_B, OUTPUT);\n", ""))
    assert "no `pin::LED`" in says(SKETCH.replace("millis()", "pin::LED"))
    assert "delay(5000)" in says(SKETCH.replace("millis() / 1000 % 2", "0); delay(5000"))
    assert "from other folders" in says('#include "/etc/passwd"\n' + SKETCH)
    assert "isn't by an author" in says(SKETCH, libs=["stranger/Thing@1.0.0"])


def test_what_was_compiled_here_counts_and_what_a_link_says_doesnt(home):
    thing = Thing.model_validate(BOX | {"circuit": CAR, "program": {"main": SKETCH}})
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=thing))
    check = lambda: next(c for c in solve(spec)[0].checks if c.id == "program")  # noqa: E731
    assert check().status == "WARN" and "Nobody has compiled it" in check().detail
    proof.put("program", program.files(thing.circuit, thing.program), "It takes 5 % of its memory.")
    assert check().status == "PASS" and "hasn't run on a real one" in check().detail


def test_a_circuit_comes_with_its_files(home):
    from bonkbuild.export import files

    thing = Thing.model_validate(BOX | {"circuit": CAR, "program": {"main": SKETCH}})
    f = files(solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=thing)))[0])
    assert {"circuit.svg", "circuit.kicad_sch", "wiring.csv", "firmware/src/main.cpp", "firmware/src/pins.h", "firmware/platformio.ini"} <= set(f)
    pytest.importorskip("numpy")  # which lays the copper
    assert "hub_board/hub_board.kicad_pcb" in f
    assert "## Circuit" in f["report.md"] and "## Program" in f["report.md"]


@pytest.mark.skipif(not program.compiler(), reason="needs PlatformIO")
def test_it_compiles_and_says_what_is_wrong():
    c = Circuit.model_validate(CAR)
    try:
        ok, said = program.compiled(c, Program(main=SKETCH))
    except RuntimeError as e:
        pytest.skip(str(e))
    assert ok and "memory" in said
    ok, said = program.compiled(c, Program(main=SKETCH.replace("millis()", "milis()")))
    assert not ok and "milis" in said


# ------------------------------------------------------------------------------------------- better sizes


def test_walls_get_thinner_but_what_was_asked_for_stays():
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(BOX | {"goals": [BOX["goals"][0] | {"at_least": 60}]})))
    before, after = solve(spec)[0], solve(tune(spec, 60))[0]
    t = after.thing.tuned
    assert after.physics["auw_g"] < before.physics["auw_g"] * 0.7 and t["after"] < t["before"] and t["tries"] > 3
    size = {s.id: s.value for s in after.thing.sizes}
    assert size["w"] == 80 and 1.6 <= size["t"] < 3
    assert all(c.status == "PASS" for c in after.checks if c.id == "goal_0")


def test_a_goal_that_is_just_missed_is_repaired_by_code():
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(BOX | {"goals": [BOX["goals"][0] | {"at_least": 100}]})))
    assert solve(spec)[0].status == "INFEASIBLE"
    assert solve(tune(spec, 60, repair=True))[0].status == "FEASIBLE"


def test_more_of_something_can_be_the_aim():
    aim = Aim(value="(w - 2 * t) * (60 - 2 * t) * (30 - base) / 1000", most=True, label="Room inside", unit="ml")
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(BOX | {"aim": aim.model_dump()})))
    t = tune(spec, 60).object.drawn.tuned
    assert t.after > t.before * 1.1 and any(s.startswith("Wall") for s in t.sizes)


def test_a_size_the_user_set_is_left_alone():
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(BOX), own={"t": 5, "base": 3}))
    assert tune(spec, 60) is spec


# ------------------------------------------------------------------------------------ the brief and the research


def test_every_number_of_the_brief_is_a_request():
    from bonkbuild.invent import asked

    goal = "A lamp that runs 12 hours, is at most 1.5 kg and glows in 3 colors. It should be cheap."
    got = asked(goal, [Ask(id="x", words="runs 12 hours", means="12 h on one charge"), Ask(id="y", words="works under water"), Ask(id="z", words="cheap")])
    assert [a.id for a in got] == ["a1", "a2", "a3", "a4"] and got[0].means
    assert not any("water" in a.words for a in got) and "1.5 kg" in got[2].words and "3 colors" in got[3].words


def test_a_request_needs_an_answer_that_exists():
    from bonkbuild.invent import answered

    asks = [Ask(id="a1", words="80 ml"), Ask(id="a2", words="cheap"), Ask(id="a3", words="blue"), Ask(id="a4", words="flies")]
    thing = Thing.model_validate(BOX | {"asks": [
        {"id": "a1", "words": "changed by the model", "by": "Room inside"}, {"id": "a2", "words": "cheap", "by": "nothing"}, {"id": "a4", "words": "flies", "unmet": True, "how": "No wings."}]})  # fmt: skip
    then, bad = answered(thing, asks, None)
    assert then.asks[0].words == "80 ml" and then.asks[0].by == "Room inside"
    assert len(bad) == 2 and "`nothing`" in bad[0] and "`a3`" in bad[1]
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=then)))[0]
    assert b.status == "INFEASIBLE" and [a["state"] for a in b.thing.asks] == ["met", "part", "open", "unmet"]
    assert b.relaxations[0].text == "Do without “flies”"


def test_a_number_with_a_source_is_the_one_of_the_source():
    from bonkbuild.invent import cited

    f = Source(id="f1", says="Grip is 32 mm.", quote="a grip of 32 mm fits most hands", url="https://example.org/a")
    size = {"id": "grip", "label": "Grip", "value": 32, "source": "f1"}
    assert cited(Thing.model_validate(BOX | {"sizes": [*BOX["sizes"], size]}), [f])[1] == []
    assert "is 40 and names `f1`" in cited(Thing.model_validate(BOX | {"sizes": [*BOX["sizes"], size | {"value": 40}]}), [f])[1][0]
    assert "no fact `f9`" in cited(Thing.model_validate(BOX | {"sizes": [*BOX["sizes"], size | {"source": "f9"}]}), [f])[1][0]


def test_only_facts_that_are_on_their_page_count(home, monkeypatch):
    pytest.importorskip("pydantic_ai")
    from bonkbuild import agents, models, study

    page = b"<p>The drag coefficient of a <b>small</b> boat is 0.42 at this speed.</p>"

    class Web:
        def get(self, url):
            return page

    monkeypatch.setattr(study, "public", lambda url: url.startswith("https://"))
    good = {"n": 1, "says": "The drag coefficient is 0.42.", "quote": "drag coefficient of a small boat is 0.42", "url": "https://example.org/boats"}
    bad = [good | {"quote": "drag coefficient of a small boat is 0.5"}, good | {"says": "It is 0.42 at 3 m/s."}, good | {"url": "http://127.0.0.1/"}]
    web = Web()
    assert [bool(study.problem(study.Finding(**f), web)) for f in [good, *bad]] == [False, True, True, True]

    answers = iter([[bad[0]], [good]])
    asked = []

    class Agent:
        def run_sync(self, text):
            asked.append(text)
            return type("R", (), {"output": study.Findings(facts=next(answers))})

    monkeypatch.setattr(models, "online", lambda m: "some")
    monkeypatch.setattr(agents, "_agent", lambda *a, **k: Agent())
    facts = study.study("a boat", ["How much drag?"], "some", web)
    assert [f.id for f in facts] == ["f1"] and "doesn't have the number" in asked[1]
    assert proof.get("source", [facts[0].quote, facts[0].url])


def test_pin_names_are_compared_with_the_makers_page(home, monkeypatch):
    from bonkbuild import study

    c = Circuit.model_validate({**CAR, "devices": [d | {"source": "f1"} if d["id"] == "imu" else d for d in CAR["devices"]]})
    f = Source(id="f1", says="Pins", quote="VCC GND SDA SCL", url="https://example.org/imu")
    monkeypatch.setattr(study, "public", lambda url: True)
    web = type("W", (), {"get": lambda self, url: b"<td>VCC</td><td>GND</td><td>SDA</td><td>SCK</td>"})()
    assert re.search(r"`imu`: SCL is not on", study.pins(c, [f], web)[0]) and "Motion sensor" in study.seen(c, [f])[1]
    web = type("W", (), {"get": lambda self, url: b"<td>VCC</td><td>GND</td><td>SDA</td><td>SCL</td>"})()
    assert study.pins(c, [f], web) == [] and study.seen(c, [f])[0] == ["Motion sensor"]


def test_what_an_expert_would_look_at_is_answered_too():
    from bonkbuild.invent import Topic, _told, answered, expected

    t = Thing.model_validate({**BOX, "asks": [{"id": "e1", "words": "Spills", "by": "Room inside", "how": "It holds more than that."}, {"id": "e2", "words": "x", "unmet": True, "how": "No lid."}]})
    asks = [Ask(id="a1", words="a tray"), *expected([Topic(what="Spilling", means="It holds 80 ml.", question="?"), Topic(what="Dust", means="", question="?")])]
    told = _told("a tray", asks, [])
    assert told.index("What was asked for") < told.index('`a1`: "a tray"') < told.index("any good") < told.index("`e1`")
    t, bad = answered(t, asks, None)
    assert len(bad) == 1 and "`a1`" in bad[0]
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=t)))[0]
    by = {c.id: c for c in b.checks}
    assert by["ask_e2"].status == "WARN" and by["ask_e2"].label == "Dust"  # nobody asked for it, so it doesn't stop the design
    assert [(a["words"], a["expert"], a["state"]) for a in b.thing.asks] == [("a tray", False, "open"), ("Spilling", True, "met" if by["goal_0"].status == "PASS" else "unmet"), ("Dust", True, "unmet")]


def test_why_it_is_built_like_this_has_to_be_said():
    from bonkbuild.invent import reasoned

    f = [Source(id="f1", says="s", quote="q", url="https://example.org")]
    ways = [{"name": n, "good": "g", "bad": "b"} for n in ("Printed", "Folded")]
    about = lambda **kw: reasoned(Thing.model_validate({**BOX, "concept": {"options": ways, "chosen": "Printed", "why": "w", **kw}}), f)  # noqa: E731
    assert "is missing" in reasoned(Thing.model_validate(BOX), f)[0]
    assert about(sources=["f1"]) == []
    assert "names no fact" in about()[0]
    assert "none of its" in about(sources=["f1"], chosen="Cast")[0]
    assert "don't exist: f9" in about(sources=["f9"])[0]


def test_only_what_no_wire_joins_has_its_own_ground():
    cell = {"id": "cell", "label": "Battery of the remote", "pins": [pin("+", "power_out", 3, 4.2, 500), pin("-", "ground")]}
    radio = {"id": "radio", "label": "Remote", "pins": [pin("VCC", "power_in", 3, 5, 100), GND, pin("TX", "out", high=3.3)]}
    apart = [{"id": "R_VCC", "pins": ["cell.+", "radio.VCC"]}, {"id": "R_GND", "pins": ["cell.-", "radio.GND"]}]
    says = lambda wires: " ".join(circuit.look(Circuit.model_validate({**CAR, "devices": [*CAR["devices"], cell, radio], "wires": wires})).wrong)  # noqa: E731
    assert "One ground" not in says([*CAR["wires"], *apart])
    joined = [w | {"pins": [*w["pins"], "radio.TX"]} if w["id"] == "SCL" else w for w in CAR["wires"]]
    assert "`GND` and `R_GND` aren't connected with each other" in says([*joined, *apart])


def test_as_small_as_possible_is_neither_met_nor_missed():
    from bonkbuild.invent import answered

    asks = [Ask(id="a1", words="as small as possible")]
    t = Thing.model_validate({**BOX, "asks": [{"id": "a1", "words": "x", "unmet": True, "how": "It is 80 mm."}]})
    assert "`aim` is for" in answered(t, asks, None)[1][0]
    t, bad = answered(t.model_copy(update={"aim": Aim(value="all_long", label="Length", unit="mm")}), asks, None)
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=t)))[0]
    assert bad == [] and not [c for c in b.checks if c.id == "ask_a1"] and b.thing.asks[0]["state"] == "aim"


def test_a_target_nobody_asked_for_doesnt_stop_it():
    goal = {"label": "Length", "value": "all_long", "at_most": 45, "unit": "mm", "why": "Small is better."}
    one = lambda **kw: next(c for c in solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate({**BOX, "goals": [goal | kw]}))))[0].checks if c.id == "goal_0")  # noqa: E731
    assert one().status == "FAIL"
    assert one(target=True).status == "WARN" and "Our own target was 45" in one(target=True).detail
