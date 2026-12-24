"""The board that joins the circuit of something new: what may run through it, what may not, and does the copper match the wires?"""

import re
from copy import deepcopy

import pytest

pytest.importorskip("numpy")
from bonkbuild.design.board import too_close
from bonkbuild.things import hub
from bonkbuild.things.model import Circuit

from .test_design import CAR, GND, pin


def boat() -> Circuit:
    """A motor that draws 40 A, a servo, a divider that measures the battery, and a remote control with a circuit of its own."""
    big = {"devices": [
        {"id": "bat", "label": "Battery 3S", "pins": [pin("+", "power_out", 9, 12.6, 60000), pin("-", "ground")]},
        {"id": "fuse", "label": "Fuse", "value": "50 A", "pins": [pin("1", "passive"), pin("2", "passive")], "through": [["1", "2"]]},
        {"id": "esc", "label": "Motor controller", "pins": [pin("BAT+", "power_in", 6, 13, 40000), pin("BAT-", "ground"), pin("SIG", "in", high=5), pin("M+", "passive"), pin("M-", "passive")]},
        {"id": "motor", "label": "Motor", "pins": [pin("+", "passive"), pin("-", "passive")]},
        {"id": "buck", "label": "5 V regulator", "pins": [pin("VIN", "power_in", 6, 30, 1000), pin("VOUT", "power_out", 4.9, 5.1, 3000), GND]},
        {"id": "mcu", "label": "ESP32", "pins": [pin("5V", "power_in", 4.5, 5.5, 300), GND, pin("IO4", "out", high=3.3, gpio=4), pin("IO5", "out", high=3.3, gpio=5), pin("IO34", "in", high=3.3, gpio=34)]},
        {"id": "servo", "label": "Servo", "pins": [pin("V+", "power_in", 4.5, 6, 900), GND, pin("SIG", "in", high=5)]},
        {"id": "r1", "label": "Upper resistor", "value": "100 kΩ", "pins": [pin("1", "passive"), pin("2", "passive")]},
        {"id": "r2", "label": "Lower resistor", "value": "27 kΩ", "pins": [pin("1", "passive"), pin("2", "passive")]},
        {"id": "cell", "label": "Battery of the remote", "pins": [pin("+", "power_out", 3, 4.2, 1000), pin("-", "ground")]},
        {"id": "stick", "label": "Remote", "pins": [pin("VIN", "power_in", 3, 5, 200), GND]},
    ], "wires": [
        {"id": "BAT", "pins": ["bat.+", "fuse.1"]}, {"id": "VBAT", "pins": ["fuse.2", "esc.BAT+", "buck.VIN", "r1.1"]},
        {"id": "V5", "pins": ["buck.VOUT", "mcu.5V", "servo.V+"]}, {"id": "GND", "pins": ["bat.-", "esc.BAT-", "buck.GND", "mcu.GND", "servo.GND", "r2.2"]},
        {"id": "THROTTLE", "pins": ["mcu.IO4", "esc.SIG"]}, {"id": "STEER", "pins": ["mcu.IO5", "servo.SIG"]}, {"id": "SENSE", "pins": ["r1.2", "r2.1", "mcu.IO34"]},
        {"id": "MA", "pins": ["esc.M+", "motor.+"]}, {"id": "MB", "pins": ["esc.M-", "motor.-"]},
        {"id": "REMOTE", "pins": ["cell.+", "stick.VIN"]}, {"id": "GND2", "pins": ["cell.-", "stick.GND"]},
    ]}  # fmt: skip
    return Circuit.model_validate({"controller": "mcu", "board": "esp32dev"} | big)


def test_big_currents_stay_wires_and_their_way_back_too():
    p = hub.plan(boat())
    on = {d.id: dict(c) for d, c in [*p.plugs, *p.small]}
    assert "BAT+" not in on["esc"] and on["esc"]["SIG"] == "THROTTLE"
    assert max(p.amps.values()) <= hub.MOST
    text = "\n".join(p.wires)
    assert "Fuse 2 to Motor controller BAT+, up to 4" in text and "Motor controller M+ to Motor +" in text
    assert "GND: Battery 3S - to Motor controller BAT-" in text
    assert on["buck"]["VIN"] == on["r1"]["1"] == "VBAT" and "bat" not in on
    assert p.taps == ["2 A for VBAT from Fuse 2"]  # 1 A for the regulator, and something to spare


def test_the_remote_control_isnt_on_the_boats_board():
    p = hub.plan(boat())
    assert not {"cell", "stick"} & {d.id for d, _ in p.plugs}
    assert "REMOTE" not in p.amps and all("Remote" not in x for x in p.wires)


@pytest.mark.parametrize("c", [boat(), Circuit.model_validate(CAR)], ids=["boat", "car"])
def test_every_wire_is_copper(c):
    b = hub.made(c, "Test")
    assert b.failed == [] and hub.missing(c, b) == [] and too_close(b) == []
    w, h = b.outline[2]
    assert all(abs(x) < w and abs(y) < h for _, _, x, y, *_ in b.pads())
    wrong = deepcopy(b)
    next(p for q in wrong.comps for p in q.pads if p.net not in ("", "GND")).net = "GND"
    assert hub.missing(c, wrong)


def test_two_parts_with_one_name_and_long_plugs():
    c = boat()
    twin = c.devices[6].model_copy(update={"id": "servo2"})
    wires = [w.model_copy(update={"pins": [*w.pins, *(x.replace("servo.", "servo2.") for x in w.pins if x.startswith("servo."))]}) for w in c.wires]
    b = hub.made(c.model_copy(update={"devices": [*c.devices, twin], "wires": wires}), "Test")
    assert {"Servo", "Servo #2"} <= {q.value for q in b.comps}
    many = [pin(f"IO{i}", "io", high=3.3, gpio=i) for i in range(12, 19)]
    text = c.model_dump()
    text["devices"][5]["pins"] += many
    text["devices"].append({"id": "keys", "label": "Keys", "pins": [pin(f"K{i}", "io", high=3.3) for i in range(12, 19)]})
    text["wires"] += [{"id": f"KEY{i}", "pins": [f"mcu.IO{i}", f"keys.K{i}"]} for i in range(12, 19)]
    long = Circuit.model_validate(text)
    b = hub.made(long, "Test")
    assert hub.missing(long, b) == [] and {"ESP32, 1 of 2", "ESP32, 2 of 2"} <= {q.value for q in b.comps}
    assert all(len(q.pads) <= hub.PLUG for q in b.comps)


def test_its_files_and_where_it_goes():
    f = hub.files(boat(), "Boat <1>", [("Main board", 40, 30)])
    assert {"hub_board/hub_board.kicad_pro", "hub_board/hub_board.kicad_pcb", "hub_board/hub_board.kicad_sch", "hub_board/parts.csv", "hub_board/README.md"} <= set(f)
    assert "Main board, is only 40 × 30 mm" in f["hub_board/README.md"] and "Nobody has made this board" in f["hub_board/README.md"]
    assert "It fits where the drawing has Tray" in hub.files(boat(), "Boat", [("Tray", 90, 90)])["hub_board/README.md"]
    assert "100 kΩ, 1/4 W" in f["hub_board/parts.csv"] and "JST B3B-XH-A" in f["hub_board/parts.csv"]
    assert f["hub_board/hub_board.svg"].count("<title>THROTTLE") >= 2 and not re.search(r"&(?!amp;|lt;|gt;|quot;|#)", f["hub_board/hub_board.svg"])


def test_whoever_draws_it_hears_its_size():
    from bonkbuild.invent import _hub

    w, h = hub.made(boat(), "x").outline[2]
    assert f"{2 * w:g} × {2 * h:g} × 1.6 mm" in _hub(boat())[0] and f"±{w - 4:g}, ±{h - 4:g}" in _hub(boat())[0]


def test_nothing_to_join():
    c = Circuit.model_validate({"devices": [
        {"id": "bat", "label": "Battery", "pins": [pin("+", "power_out", 2, 3, 500), pin("-", "ground")]},
        {"id": "led", "label": "Lamp", "pins": [pin("+", "power_in", 2, 4, 20), pin("-", "ground")]}],
        "wires": [{"id": "V", "pins": ["bat.+", "led.+"]}, {"id": "GND", "pins": ["bat.-", "led.-"]}]})  # fmt: skip
    assert hub.files(c, "Lamp") == {}


def test_without_a_controller_there_is_nothing_to_plug_into() -> None:
    lamp = Circuit.model_validate({
        "devices": [{"id": "bat", "label": "Battery", "pins": [pin("+", "power_out", 4.5, 5.5, 2000), pin("-", "ground")]},
                    {"id": "lamp", "label": "Lamp", "pins": [pin("V", "power_in", 4, 6, 300), pin("G", "ground")]},
                    {"id": "fan", "label": "Fan", "pins": [pin("V", "power_in", 4, 6, 200), pin("G", "ground")]}],
        "wires": [{"id": "BAT", "pins": ["bat.+", "lamp.V", "fan.V"]}, {"id": "ZERO", "pins": ["bat.-", "lamp.G", "fan.G"]}],
    })  # fmt: skip
    assert hub.files(lamp, "Lamp") == {} and hub.size(lamp) == ""
