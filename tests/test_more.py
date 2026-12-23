"""The readers of single shops, on pieces of their real pages."""

import io
import json
import tarfile

import pytest

from bonkbuild import invent
from bonkbuild.library import more, sources, update
from bonkbuild.library.item import KINDS, Item
from bonkbuild.things.model import Thing

BATTERY = """<h1 class="t">Tattu 30000mAh 6S 22.2V Lipo Battery | AS150+XT150 | UAV Classic</h1><meta property="product:price:amount" content="532.99" />
<tr data-field-name="Capacity(mAh)" data-field-value="30000mAh"><tr data-field-name="Brand" data-field-value="Tattu"><tr data-field-name="Voltage(V)" data-field-value="22.2V">
<tr data-field-name="Max Burst discharge Rate (C)" data-field-value="50"><tr data-field-name="Part Number" data-field-value="TAA30K6S25ASX">
<tr data-field-name="Net Weight(&#177;20g)" data-field-value="3673"><tr data-field-name="Net Weight(&#177;100g)" data-field-value="3505g">
<tr data-field-name="Dimension(LxWxT)" data-field-value="217x120x65mm"><tr data-field-name="Cycle Life" data-field-value="&gt;500 Cycles">"""
MOTOR = """{"@graph":[{"@type":"Product","@id":"x","name":"XING 2814 2-6S FPV Motor","offers":{"price":"38.99"}}]}
<div class="new_overview-title" style="">Specifications</div> <div class="new_overview-desc" style=""> <p>Model: XING 2814 Motor</p> <p>KV: 880KV/1100KV&nbsp;</p>
<p>Weight: 88.3g</p> <p>Dimension: &phi;36*46mm</p> <p>Peak Current: 50.9A/43.9A&nbsp;</p> <p>Shaft Diameter: 5mm</p> </div>"""
CUBE = """<h1 class="title">{title}</h1> item_category: "Product Series", item_category2: "{group}"
    price: 399.90
<div class="basicParameterBox"><table>{rows}</table><table><tr><td>category</td><td>Model</td><td>Weight (G)</td><td>Size (diameter *length) MM</td></tr>
<tr><td>DW</td><td>DW10</td><td>840</td><td>&#1060;100*148</td></tr><tr><td>DW</td><td>DW15</td><td>1260</td><td>Φ130.6*174.5</td></tr></table>"""
THRUSTER = CUBE.format(title="DW15", group="Underwater Thruster", rows="<tr><td>Rated power</td><td>750W</td><td>Maximum mooring thrust</td><td>≥15kgf</td></tr>"
                       "<tr><td>Weight</td><td>1300g(in the air) 735g(in the water)</td><td>Usage tips</td><td>Rinse it</td></tr>")  # fmt: skip
ACTUATOR = CUBE.format(title="AK10-9 V3.0 KV60", group="Robotic Actuator", rows="<tr><td>Rated Torque (Nm)</td><td>18</td><td>Rated Power V</td><td>48</td></tr>"
                       "<tr><td>Peak Torque N·m</td><td>53</td><td>Motor Weight (g)</td><td>940</td></tr>")  # fmt: skip
ENCODER = """<meta name="description" content="28 mm,  48 ~ 2048 PPR, Incremental, Capacitive Modular Encoder"><h1>AMT10 Series</h1>
<table><tr><th>Type</th><th>Description</th><th>Select</th></tr><tr><td>Series</td><td>AMT10</td></tr><tr><td>Input Voltage (Vdc)</td><td>3.6 ~ 5.5</td></tr></table>
<table><tr><td>1</td><td>$20</td></tr></table>"""


def test_a_battery():
    i = more._gens("https://genstattu.com/tattu-30000mah.html", BATTERY)
    assert (i.id, i.kind, i.maker, i.name) == ("gens-taa30k6s25asx", "battery", "Tattu", "Tattu 30000mAh 6S 22.2V Lipo Battery")
    assert (i.size_mm, i.grams, i.usd) == ([217, 120, 65], 3505, 532.99)
    assert i.specs == {"Voltage": "22.2 V", "Capacity": "30000 mAh", "Discharge for a short time": "50C", "Lasts": ">500 Cycles"}
    assert more._gens("https://genstattu.com/cap.html", "<h1>Gens ace cap</h1>") is None


def test_one_motor_in_two_windings():
    a, b = more._iflight("https://shop.iflight.com/xing-x2814-pro838", MOTOR)
    assert (a.id, b.id) == ("iflight-xing-x2814-kv880", "iflight-xing-x2814-kv1100") and b.name == "iFlight XING 2814 2-6S FPV Motor 1100 KV"
    assert (a.specs["Peak Current"], b.specs["Peak Current"]) == ("50.9A", "43.9A") and a.specs["Shaft Diameter"] == "5mm"
    assert (a.size_mm, a.round, a.grams, a.usd) == ([36, 36, 46], True, 88.3, 38.99)
    assert more._iflight("https://shop.iflight.com/x-pro1", MOTOR.replace("FPV Motor", "Motor Mount")) == []


def test_a_small_propeller_is_named_by_its_size():
    page = MOTOR.replace("XING 2814 2-6S FPV Motor", "Nazgul T5136 Tri-blade Prop").replace("<p>Weight", "<p>Blades: 3 blades</p><p>Pitch: 3.4</p><p>Weight")
    (i,) = more._iflight("https://shop.iflight.com/nazgul-t5136-pro9", page)
    assert (i.kind, i.specs["Diameter"], i.specs["Pitch"], i.specs["Blades"]) == ("propeller", "5.1 in", "3.6 in", "3")
    assert more._inches("HQ 11X7.5X3 Macroquad Prop", {"Pitch": "7.5mm"}) == (11, 7.5, 3) and more._inches("Prop Set", {"Pitch": "2"}) is None
    assert more._inches("GEMFAN 1050 Prop", {"Propeller Diameter": "10 inch", "Pitch": "5", "Blades": "3"}) == (10, 5, 3)


def test_a_thruster_knows_its_weight_in_water():
    (i,) = more._cubemars("https://www.cubemars.com/product/dw15-underwater-thruster.html", THRUSTER)
    assert (i.kind, i.name, i.grams, i.size_mm, i.round, i.usd) == ("thruster", "CubeMars DW15 underwater thruster", 1300, [130.6, 130.6, 174.5], True, 399.9)
    assert i.specs == {"Rated power": "750W", "Maximum mooring thrust": "≥15kgf", "Weight in water": "735 g"}


def test_units_from_the_name_of_a_row():
    (i,) = more._cubemars("https://www.cubemars.com/product/ak10-9-robotic-actuator.html", ACTUATOR)
    assert (i.kind, i.grams, i.size_mm) == ("actuator", 940, None)
    assert i.specs == {"Rated Torque": "18 Nm", "Rated Voltage": "48 V", "Peak Torque": "53 Nm"}
    assert more._whole("Speed, Max. (RPM)", "15000, 7500") == ("Speed, Max.", "15000, 7500 rpm")
    assert more._whole("Plug (A)", "XT30") == ("Plug (A)", "XT30")


def test_an_encoder():
    i = more._samesky("https://www.sameskydevices.com/product/motion-and-control/rotary-encoders/incremental/modular/amt10-series/amt102-v", ENCODER)
    assert (i.id, i.name, i.kind) == ("samesky-amt102-v", "Same Sky AMT102-V rotary encoder", "encoder")
    assert i.specs == {"In short": "28 mm, 48 ~ 2048 PPR, Incremental, Capacitive Modular Encoder", "Series": "AMT10", "Input Voltage": "3.6 ~ 5.5 V"}


def test_sizes_in_words():
    assert more._sides("Dimensions LxWxH (mm)", "40 x 40 x 4") == [40, 40, 4] and more._sides("Dimensions LxWxH (in)", "2 x 2 x 1") == [50.8, 50.8, 25.4]
    motor = ENCODER.replace("28 mm,  48 ~ 2048 PPR, Incremental", "1.26 in Length, 9.2 oz-in").replace(
        "<tr><td>Series</td>", "<tr><td>Frame Size</td><td>NEMA 11</td></tr><tr><td>Max Holding Torque (oz-in)</td><td>9.2</td></tr><tr><td>Series</td>")  # fmt: skip
    i = more._samesky("https://www.sameskydevices.com/product/motion-and-control/stepper-servo-motors/nema11-13", motor)
    assert (i.kind, i.size_mm, i.specs["Max Holding Torque"]) == ("stepper", [28.2, 28.2, 32.0], "9.2 oz-in")


SHOP = """<h1 class="productView-title">{}</h1><ul class="breadcrumbs">Shop {}</ul><th class="product-specsTable-headerCell">Material</th> <td class="product-specsTable-cell">Steel</td>
<th class="product-specsTable-headerCell">Finish</th> <td class="product-specsTable-cell">None</td>"brand": {{"@type": "Brand", "name": "Actobotics®"}} "sku": "535198" """


def test_a_bearing_is_as_large_as_its_name_says_and_mounts_are_left_out():
    url = "https://www.servocity.com/some-part/"
    i = more._servocity(url, SHOP.format('1/4" ID Flanged Ball Bearing (1/2" OD, 3/16" Thickness) - 2 Pack', "Bearings"))
    assert (i.id, i.kind, i.maker, i.size_mm, i.round) == ("servocity-535198", "bearing", "Actobotics", [12.7, 12.7, 4.76], True)
    assert more._servocity(url, SHOP.format('4.50" x 1/4" O-Ring Belts', "Belts")).kind == "other"
    assert more._servocity(url, SHOP.format("40 Tooth Hub Mount Sprocket", "Sprockets")).kind == "gear"
    servo = SHOP.replace("Finish", "Output Shaft Style").replace("None", "H25T Spline").replace("Material", "Stall Torque (6.0V)")
    assert more._servocity(url, servo.format("Daryl (Nylon Gears, 53 oz-in)", "Gears")).kind == "servo"
    for name in ('6.0" Standard Hitec Battery Lead', "Skate Wheel Mount (Hub)", "V-Wheel Standoff A (4 pack)", "Super Duty Linear Actuator Mounting Bracket", "M3 Pan Head Screw"):
        assert more._servocity(url, SHOP.format(name, "Parts")) is None, name


def test_boards_but_no_bare_chips():
    d = {"build": {"mcu": "esp32s3", "f_cpu": "240000000L"}, "connectivity": ["wifi", "ble", "ethernet", "can"], "frameworks": ["arduino"], "name": "XIAO ESP32S3",
         "upload": {"flash_size": "8MB", "maximum_ram_size": 327680, "maximum_size": 8388608}, "url": "https://example.org/xiao", "vendor": "Seeed Studio"}  # fmt: skip
    files = {"seeed_xiao_esp32s3": d, "ATmega328P": d | {"name": "ATmega328P/PA", "vendor": "Microchip"}, "old": d | {"url": "http://example.org"}}
    tar = io.BytesIO()
    with tarfile.open(fileobj=tar, mode="w:gz") as t:
        for name, x in files.items():
            data = json.dumps(x).encode()
            info = tarfile.TarInfo(f"platform/boards/{name}.json")
            info.size = len(data)
            t.addfile(info, io.BytesIO(data))
    _, items = more.boards(type("W", (), {"get": lambda self, url: tar.getvalue()})())
    assert {i.id for i in items} == {"pio-seeed-xiao-esp32s3"} and items[0].name == "Seeed Studio XIAO ESP32S3 board"
    assert items[0].specs | {} == {"Chip": "ESP32S3", "Speed": "240 MHz", "Memory": "320 kB", "Flash": "8 MB", "Radio": "Wi-Fi, Bluetooth", "Program with": "arduino",
                                   "PlatformIO board": "seeed_xiao_esp32s3"}  # fmt: skip


def test_every_source_is_named_everywhere():
    assert set(update.SOURCES) == set(sources.ALL) == set(sources.LINKS) and set(update.EVERY) < set(update.SOURCES)
    assert {k for _, k in [*more.IF, *more.CM] if k} | {k for k, _ in more.SS.values()} <= set(KINDS)


def test_a_source_that_fails_stops_no_other(monkeypatch, tmp_path):
    part = Item(id="a", name="A", kind="other")

    def broken(web):
        raise ValueError("no table")

    monkeypatch.setattr(sources, "ALL", {"apc": lambda web: ("Fine", [part]), "jlc": broken})
    said = []
    assert update.collect([], tmp_path, say=said.append) == 1
    assert (tmp_path / "apc.jsonl").exists() and not (tmp_path / "jlc.jsonl").exists() and any("jlc: kept the old list" in s for s in said)


def test_the_weight_in_water_gets_into_the_drawing(monkeypatch):
    pytest.importorskip("pydantic_ai")
    part = Item(id="cubemars-dw15", name="DW15", kind="thruster", specs={"Weight in water": "735 g"}, grams=1300, usd=400)
    monkeypatch.setattr(invent, "get", lambda id: part)
    piece = {"id": "t", "label": "Thruster", "make": "buy", "part": "cubemars-dw15", "shapes": [{"kind": "box", "size": [9, 9, 9]}]}
    thing, bad = invent.fill(Thing.model_validate({"name": "Robot", "pieces": [piece]}))
    assert not bad and (thing.pieces[0].grams, thing.pieces[0].wet_grams) == (1300, 735)
