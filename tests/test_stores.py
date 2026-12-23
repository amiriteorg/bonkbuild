"""The readers of the shops for rails, springs, magnets, cells and the like, on pieces of their real pages."""

import json

import pytest

from bonkbuild.library import stores
from bonkbuild.library.item import Item, amounts


def ld(**x):
    return f'<script type="application/ld+json">{json.dumps({"@context": "https://schema.org", "@graph": [{"@type": "Product"} | x]})}</script>'


SPINDLE = ld(name="TR 10x4P2 Trapezoidal threaded spindle RPTS right", sku="9709", url="https://www.motedis.com/en/TR-10x4P2", additionalProperty=[
    {"name": "Pitch (P)", "value": "4mm"}, {"name": "Diameter (D)", "value": "10mm"}, {"name": "Core diameter (D2)", "value": "6,90mm"},
    {"name": "Weight (kg / m)", "value": "0,482 kg/m"}]) + "<h1>TR 10x4P2</h1> <b>7,66€</b> Excl. VAT <i>7,66€/m</i> 9,19€ incl. 20% VAT"  # fmt: skip
NUT = ld(name="T-nut with spring ball B-Type slot 8 [M6]", sku="77", weight={"value": 0.0102, "unitCode": "KGM"},
         additionalProperty=[{"name": "Size", "value": "M6"}]) + "<h1>T-nut</h1> <b>2,40€</b> Excl. VAT 10 × 0,24€/pcs."  # fmt: skip
PUMP = ld(name="Gravity: Peristaltic Pump (12V)", sku="DFR0523", offers={"price": 39.9, "priceCurrency": "USD"}) + (
    '<script type="application/ld+json">{"@type":"BreadcrumbList","itemListElement":[{"name":"Home"},{"name":"Modules"},{"name":"Pumps"},{"name":"x"}]}</script>'
    "<a>Specification</a> <h4>Specification</h4><ul><li>Working Voltage：5V~6V</li><li>Flow Rate: 45ml/min</li><li>Dimension: 5.5*3.2*4.0cm</li>"
    "<li>Weight: 0.12kg</li></ul><h4>Shipping List</h4><p>Pump: 1</p>")  # fmt: skip
MAGNET = """<title>Buy Disc magnet 10 x 3 mm, Nickel-plated, 10 pcs. - supermagnete.de</title> Price and rebate 10 pcs. 0,50&nbsp;EUR ea.
<h2>Technical data</h2><table><tr><th>Attribute name</th><th>Attribute value</th></tr><tr><td>Article ID</td><td>S-10-03-N <i>EAN</i></td></tr>
<tr><td>Diameter</td><td>10&nbsp;mm</td></tr><tr><td>Height</td><td>3&nbsp;mm</td></tr><tr><td>Strength</td><td>approx. 1,8&nbsp;kg (approx. 17,7&nbsp;N)</td></tr>
<tr><td>Material</td><td>NdFeB</td></tr><tr><td>Magnetisation</td><td>N42</td></tr><tr><td>Weight</td><td>1,8&nbsp;g</td></tr></table>"""


def spring(**x):
    return "".join(f"<td>{k}</td><td>{v}</td>" for k, v in x.items())


PRESS = {"Published Stock Code": "CIM040DC05S", "Product Type": "Compression Spring", "Rate (N/mm)": "0.36", "Free Length (mm)": "25.50", "Outside Diameter (mm)": "3.60",
         "Wire Diameter (mm)": "0.40", "Solid Height (mm)": "8.60", "Load at Solid Height (N)": "6.00", "Total Coils": "20.500", "Material": "Stainless Steel"}  # fmt: skip
TURN = {"Published Stock Code": "LTL040E10S", "Product Type": "Torsion Spring", "Rate (N/mm)": "1.30", "Body Length (mm)": "4.24", "Outside Diameter (mm)": "14.02",
        "Wire Diameter (mm)": "1.02", "Total Coils": "3.167", "Max Torque (N-mm)": "156.032"}  # fmt: skip
CELL = ld(name="EVE INR21700-50E 5000mAh - 15A") + "".join(f"<tr><th>{k}</th><td>{v}</td></tr>" for k, v in {
    "Weight": "68 g", "Brand": "EVE", "Size": "21700", "Battery chemistry": "Li-ion", "Voltage": "3.6V", "Typ. capacity - mAh": "5000", "Discharge current - A": "15",
    "Height - mm": "70.15", "Diameter in mm": "21.15"}.items()) + "<p>€2.82</p> <p>Excl. Tax: €2.33</p>"  # fmt: skip
TUBE = "<title>20mm (17mm) Roll Wrapped Carbon Fibre Tube; 1m, 2m - Easy Composites</title><p>Specification</p><p>Weight and Dimensions</p>" + "".join(
    f"<b>{k}</b><i>{v}</i><i>{u}</i>" for k, v, u in (("Length", 1000, "mm"), ("OD Tolerance (mm)", 0.2, "mm"), ("Outside Diameter (OD)", 20, "mm"),
        ("Inside Diameter (ID)", 17, "mm"), ("Weight per metre", 139, "g"))) + "<b>Product Data</b><b>Construction</b><i>Roll Wrapped</i><b>Gross Weight</b><p>PRICE</p><b>€28.40</b>"  # fmt: skip
PANEL = """<h1>5 Watt 6 Volt Solar Panel - ETFE</h1><meta property="product:price:amount" content="35"> "sku": "P105"
<li>148 x 223 x 4 mm</li><li>188 grams</li><li>Open Circuit Voltage: 7.28V</li><li>Peak Voltage: 6.23V</li><li>Peak Power: 5.89W</li>"""


def test_a_lead_screw_is_sold_by_the_meter():
    i = stores._motedis("u", SPINDLE, 1.2)
    assert (i.id, i.kind, i.name) == ("motedis-9709", "linear", "TR 10x4P2 Trapezoidal threaded spindle RPTS right, 1 m")
    assert (i.size_mm, i.round, i.grams, i.usd, i.worked_out) == ([1000, 10, 10], True, 482, 9.19, ["usd"])
    assert i.specs == {"Pitch (P)": "4mm", "Diameter (D)": "10mm", "Core diameter (D2)": "6.90mm"}


def test_a_slot_nut_is_no_spring_and_costs_what_one_costs():
    i = stores._motedis("u", NUT, 1.0)
    assert (i.kind, i.usd, i.grams, i.size_mm) == ("nut", 0.24, 10.2, None)


def test_a_rail_weighs_what_its_length_weighs_and_a_shaft_what_steel_does():
    rail = ld(name="Linear guide rail AR/HR20-N, L = 1320mm", sku="1", weight={"value": 3.0096, "unitCode": "KGM"},
              additionalProperty=[{"name": "- Weight of rail", "value": "2280g/m"}]) + "<h1>Rail</h1> 89,41€/pcs"  # fmt: skip
    assert stores._motedis("u", rail, 1.0).grams == 3009.6
    shaft = stores._motedis("u", ld(name="Precision shaft 10 mm h6 - steel - hardened and ground", sku="2") + "<h1>Shaft</h1> 6,59€/m", 1.0)
    assert shaft.size_mm == [1000, 10, 10] and shaft.grams == pytest.approx(616, abs=1) and "grams" in shaft.worked_out
    roller = stores._motedis("u", ld(name="Roller 75 plate fitting with brake", sku="3") + "<h1>Roller</h1> 5,93€/pcs", 1.0)
    assert roller.kind == "wheel"


@pytest.mark.parametrize(("name", "kind"), [
    ("I2C LIS2DW12 Triple Axis Accelerometer Sensor (±2g)", "sensor"), ("Dual Digital Potentiometer", "switch"), ("3-Wire 8-Digit Serial LED Display Module", "display"),
    ("28 PCS Universal DC Adapter Kit", None), ("2.4GHz Mini Wireless QWERTY Keyboard", None), ("DB9 Male to RJ45 Female Adapter", "connector"),
    ("Industrial PLC Module with Arduino Nano CPU", "board"),
])
def test_what_a_module_from_dfrobot_is(name, kind):
    i = stores._dfrobot("u-1.html", PUMP.replace("Peristaltic Pump (12V)", name).replace("0.12kg", "9±1g"))
    assert (i and i.kind) == kind and (not i or i.grams == 9)


def test_a_block_magnet_says_its_size_in_one_line():
    page = MAGNET.replace("Diameter", "Size").replace("10&nbsp;mm", "30 x 10 x 5 mm").replace("<tr><td>Height</td><td>3&nbsp;mm</td></tr>", "")
    i = stores._magnet("u", page, 1.0)
    assert i.size_mm == [30, 10, 5] and not i.round


def test_a_module_from_dfrobot():
    i = stores._dfrobot("https://www.dfrobot.com/product-1698.html", PUMP)
    assert (i.id, i.kind, i.name) == ("dfrobot-dfr0523", "pump", "DFRobot Peristaltic Pump (12V)")
    assert (i.size_mm, i.grams, i.usd) == ([55, 32, 40], 120, 39.9)
    assert i.specs == {"Working Voltage": "5V~6V", "Flow Rate": "45ml/min", "Dimension": "5.5*3.2*4.0cm"}
    assert stores._dfrobot("u", PUMP.replace('"price": 39.9, ', "")) is None  # not sold any more


def test_sizes_as_people_write_them():
    assert stores.sides('27mm×37mm/1.06×1.46"') == (None, False)  # nothing says how high it is
    assert stores.sides("Φ25 x 70 mm") == ([25, 25, 70], True)
    assert stores.sides("19.3*16.3*6cm(L*W*H)/7.60*6.42*2.36”") == ([193, 163, 60], False)


def test_a_magnet():
    i = stores._magnet("u", MAGNET, 1.0)
    assert (i.id, i.name, i.kind) == ("magnet-s-10-03-n", "Neodymium disc magnet 10 x 3 mm, Nickel-plated", "magnet")
    assert (i.size_mm, i.round, i.grams, i.usd) == ([10, 10, 3], True, 1.8, 0.5) and i.specs["Strength"] == "approx. 1.8 kg (approx. 17.7 N)"


def test_springs_agree_with_themselves():
    i = stores._spring("u", spring(**PRESS))
    n = {k: next(lo for _, lo, _ in amounts(v)) for k, v in i.specs.items() if k in ("Length without load", "Length pressed flat", "Force pressed flat")}
    assert float(i.specs["Stiffness"].split()[0]) * (n["Length without load"] - n["Length pressed flat"]) == pytest.approx(n["Force pressed flat"], rel=0.05)
    assert i.size_mm == [3.6, 3.6, 25.5] and i.grams == pytest.approx(0.2, abs=0.01) and i.worked_out == ["grams"]
    t = stores._spring("u", spring(**TURN))
    assert t.specs["Stiffness"] == "1.3 N·mm per degree" and t.specs["Most torque"] == "0.156 N·m"  # and 120° times 1.3 is 156


def test_a_cell():
    i = stores._cell("https://www.nkon.nl/en/eve-50e.html", CELL, 1.0)
    assert (i.id, i.kind, i.maker, i.grams, i.usd) == ("nkon-eve-50e", "battery", "EVE", 68, 2.33) and i.size_mm == [21.15, 21.15, 70.15]
    assert (i.specs["Capacity"], i.specs["Most current"], i.specs["Voltage"]) == ("5000 mAh", "15 A", "3.6V")
    coin = CELL.replace("21700<", "CR2032<").replace("Diameter in mm", "x").replace("Height - mm", "y")
    assert stores._cell("https://www.nkon.nl/en/c.html", coin, 1.0).size_mm == [20, 20, 3.2]


def test_a_carbon_tube_and_a_solar_panel():
    i = stores._carbon("https://www.easycomposites.eu/20mm-tube", TUBE, 1.0)
    assert (i.name, i.size_mm, i.round, i.grams, i.usd) == ("20mm (17mm) Roll Wrapped Carbon Fibre Tube, 1 m", [1000, 20, 20], True, 139, 28.4)
    p = stores._solar("https://voltaicsystems.com/p/", PANEL)
    assert (p.id, p.kind, p.size_mm, p.grams, p.usd, p.specs["Peak Power"]) == ("voltaic-p105", "solar", [148, 223, 4], 188, 35, "5.89W")
    assert stores._solar("u", PANEL.replace("ETFE</h1>", "Bracket</h1>")) is None


def test_a_euro_in_dollars():
    class Bank:
        def text(self, url):
            return "<Cube currency='USD' rate='1.1712'/><Cube currency='JPY' rate='170.1'/>"

    assert stores.dollars(Bank()) == 1.1712 and isinstance(stores._motedis("u", NUT, 1.0), Item)


def test_a_pack_of_cells_counts_as_one_of_them():
    i = stores._cell("https://x/4x.html", CELL.replace("EVE INR21700-50E 5000mAh - 15A", "4x EVE INR21700-50E").replace("68 g", "272 g").replace("€2.33", "€10.00"), 1.0)
    assert (i.name, i.grams, i.usd, i.specs["Sold as"]) == ("EVE INR21700-50E", 68, 2.5, "pack of 4") and set(i.worked_out) == {"usd", "grams"}


def test_a_cell_that_cant_be_that_wide_or_cost_that_much():
    i = stores._cell("https://x/a.html", CELL.replace("21.15", "70.15").replace("€2.33", "€755.00"), 1.0)
    assert i.size_mm is None and "Diameter" not in i.specs and i.usd is None and not i.worked_out
