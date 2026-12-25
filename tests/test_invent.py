"""Drawing what nobody has drawn yet, with stand-in models: code has to catch what a model gets wrong."""

import pytest

pytest.importorskip("pydantic_ai")
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from bonkbuild import agents, doing, invent, pipeline
from bonkbuild.library.item import Item
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things.build import solve
from bonkbuild.things.model import Thing, Wish

BOX = {
    "name": "Sensor box",
    "about": "A box with a bearing in it.",
    "sizes": [{"id": "w", "label": "Wide", "value": 60, "min": 40, "max": 120}],
    "pieces": [
        {"id": "body", "label": "Body", "make": "print", "shapes": [{"kind": "box", "size": ["w", 40, 20]}, {"do": "cut", "kind": "box", "size": ["w - 6", 34, 20], "at": [0, 0, 3]}]},
        {"id": "roller", "label": "Bearing", "make": "buy", "part": "bearing-608", "url": "https://made.up/608", "grams": 500, "usd": 99,
         "shapes": [{"kind": "cylinder", "d": 22, "h": 7}], "at": [[0, 0, 3, 0, 0, 0]]},
    ],
    "goals": [{"label": "Outside width", "value": "w", "at_most": 80, "unit": "mm", "why": "You said at most 80 mm."}],
}  # fmt: skip


def model(*drawings, shopping=None, spec=None):
    """Answers the shopping list, then one drawing after the other. Remembers what it was told."""
    seen, left = [], list(drawings)

    def reply(messages, info):
        if not info.output_tools:
            return ModelResponse(parts=[TextPart("It works.")])  # the auditor's text
        fields = info.output_tools[0].parameters_json_schema["properties"]
        seen.append(str(messages[-1]))
        if "cant" in fields:
            args = shopping or {"parts": [{"search": "bearing 608", "why": "turns"}]}
        elif "vehicle_type" in fields:
            args = spec or {"vehicle_type": "object"}
        else:
            args = left.pop(0) if len(left) > 1 else left[0]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    m = FunctionModel(reply)
    m.seen = seen
    return m


def test_bought_parts_get_their_numbers_from_the_list():
    thing, bad = invent.fill(Thing.model_validate(BOX))
    roller = thing.pieces[1]
    assert bad == [] and "made.up" not in str(roller.url) and roller.grams != 500 and "608" in roller.note
    assert "price is an estimate" in roller.note and roller.usd == 99
    _, bad = invent.fill(Thing.model_validate(BOX | {"pieces": [BOX["pieces"][0], BOX["pieces"][1] | {"part": "bearing-9999"}]}))
    assert "isn't an id" in bad[0]


def test_a_drawing_that_comes_by_twice_says_everything_once():
    """A lake boat went through here five times, and its steps said twice that a size is an estimate."""
    own = {"id": "motor", "label": "Motor", "make": "buy", "shapes": [{"kind": "cylinder", "d": 28, "h": 45}], "grams": 130, "usd": 30, "note": "Run it slowly."}
    once, _ = invent.fill(Thing.model_validate(BOX | {"pieces": [*BOX["pieces"], own]}))
    twice, _ = invent.fill(once)
    assert [p.note for p in twice.pieces] == [p.note for p in once.pieces]
    assert once.pieces[2].note.startswith("Run it slowly. Its numbers are an estimate") and once.pieces[1].note.count("estimate") == 1


def test_a_propeller_for_the_air_stays_out_of_the_water():
    prop = {"id": "prop", "label": "Propeller", "make": "buy", "part": "gemfan_1608_3b", "shapes": [{"kind": "cylinder", "d": 40, "h": 10}], "grams": 1, "usd": 3}
    wet = BOX | {"pieces": [BOX["pieces"][0], prop], "water": {"hull": [BOX["pieces"][0]["id"]]}}
    thing, bad = invent.fill(Thing.model_validate(wet))
    assert "made for air" in bad[0] and thing.pieces[1].part is None and thing.pieces[1].url is None
    assert not invent.fill(Thing.model_validate(wet | {"water": None}))[1]


def test_a_part_drawn_in_the_wrong_size_is_found():
    small = BOX | {"pieces": [BOX["pieces"][0], BOX["pieces"][1] | {"shapes": [{"kind": "cylinder", "d": 12, "h": 4}]}]}
    thing, _ = invent.fill(Thing.model_validate(small))
    assert any("`roller` is drawn" in b for b in invent.wrong(thing, Wish(drawn=thing)))


def test_a_new_thing_goes_all_the_way_through():
    m = model(BOX | {"sizes": [{"id": "w", "label": "Wide", "value": 100}]}, BOX)
    r = pipeline.run("Invent a box for a roller, at most 80 mm wide", llm=True, model=m)
    assert r.best.status == "FEASIBLE" and r.best.thing.drawn and any("Outside width" in s and "100" in s for s in m.seen[1:])
    assert r.best.thing.open[0]["kind"] == "unproven" and "nobody has" in str(r.best.thing.open[0])
    from bonkbuild.report import verdict

    assert "nobody has built it" in verdict(r.best)


def test_a_system_that_nothing_ready_does_is_drawn_too():
    s = agents.intake("a receipt printer", model(BOX, spec={"vehicle_type": "system", "missing": ["A thermal printer"]}))
    assert s.vehicle_type == "object" and s.object.drawn and not s.missing


def test_what_never_works_out_fails_in_the_open():
    wide = BOX | {"sizes": [{"id": "w", "label": "Wide", "value": 100}]}
    wish = invent.draw("a box at most 80 mm wide", Wish(), model(wide))
    from bonkbuild.things.judge import work

    assert any(c.status == "FAIL" and c.label == "Outside width" for c in work(wish).checks)


def test_what_shouldnt_be_built_is_refused():
    with pytest.raises(invent.Refused, match="hurt"):
        invent.draw("something", Wish(), model(BOX, shopping={"cant": "This would hurt someone."}))


def test_nothing_usable_is_said():
    broken = BOX | {"pieces": [BOX["pieces"][0] | {"shapes": [{"kind": "box", "size": ["nowhere", 40, 20]}]}]}
    with pytest.raises(agents.Unusable):
        invent.draw("a box", Wish(), model(broken))


def test_what_the_list_lacks_is_looked_for_but_not_screws():
    needs = [invent.Need(search="flux capacitor 1.21 GW"), invent.Need(search="M3x12 screw"), invent.Need(search="unobtainium warp core")]
    assert [s.split(".")[0] for s in invent.lacking(needs)] == ["unobtainium warp core"]
    text = invent.offer(needs[1:])
    assert "`iso" in text and "Nothing in the list." in text


def test_after_a_while_the_best_drawing_is_taken(monkeypatch):
    """Trying five times can take a quarter of an hour. Then a drawing that isn't perfect is shown, with what fails."""
    monkeypatch.setattr(invent, "ENOUGH", -1)
    wide = BOX | {"sizes": [BOX["sizes"][0] | {"value": 100}]}
    m = model(wide, BOX)
    assert invent.draw("a box", Wish(), m).drawn.sizes[0].value == 100
    monkeypatch.setattr(invent, "ENOUGH", 720)
    assert invent.draw("a box", Wish(), model(wide, BOX)).drawn.sizes[0].value == 60


def test_a_total_used_too_early_says_where_it_works():
    """The boat needed another drawing for this, and "nothing is called" didn't say why."""
    early = BOX | {"sizes": [BOX["sizes"][0], {"id": "sinks", "label": "Sinks", "value": "all_grams / w"}]}
    thing = Thing.model_validate(early)
    assert "in the `value` of a goal" in invent.wrong(thing, Wish(drawn=thing))[0]


def test_a_correction_changes_only_what_it_names():
    thing = Thing.model_validate(BOX)
    body = BOX["pieces"][0] | {"shapes": [{"kind": "box", "size": ["w + rim", 40, 20]}]}
    f = invent.Fix.model_validate({"pieces": [body], "sizes": [{"id": "rim", "label": "Rim", "value": 4}, {"id": "w", "label": "Wide", "value": "50 + rim"}], "gone": ["roller"], "about": "New."})
    new = invent.fixed(thing, f)
    assert [s.id for s in new.sizes] == ["rim", "w"] and new.numbers()["w"] == 54  # a size stands above the ones that use it
    assert [p.id for p in new.pieces] == ["body"] and new.about == "New." and new.goals == thing.goals


def test_a_correction_that_breaks_the_drawing_is_sent_back():
    wide = BOX | {"sizes": [BOX["sizes"][0] | {"value": 100, "min": 100}]}
    seen, left = [], [wide, {"gone": ["body", "roller"]}, {"sizes": BOX["sizes"]}]

    def reply(messages, info):
        fields = info.output_tools[0].parameters_json_schema["properties"]
        seen.append(str(messages[-1]))
        args = {"parts": []} if "cant" in fields else left.pop(0)
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    thing = invent.draw("a box", Wish(), FunctionModel(reply)).drawn
    assert thing.sizes[0].value == 60 and len(thing.pieces) == 2 and "isn't valid any more" in seen[3]


@pytest.mark.parametrize(("again", "ends"), [("A box that floats low.", "A box that floats low."), ("Beam is now 60 mm.", "A box with a bearing in it.")])
def test_what_it_is_does_not_become_a_list_of_corrections(again, ends):
    """The page of a diving robot began with `Fixed the heat estimate, the 0.5 mm overlaps of the tray`."""
    wide = BOX | {"sizes": [BOX["sizes"][0] | {"value": 100, "min": 100}]}
    m = model(wide, {"sizes": BOX["sizes"], "about": "Fixed the width. The rim now fits."}, {"sizes": BOX["sizes"], "about": again})
    assert invent.draw("a box", Wish(), m).drawn.about == ends and any("tells what you corrected" in s for s in m.seen)


def test_a_model_that_gives_up_halfway_does_not_cost_the_drawing():
    """A plan's limit, a broken line or an answer that takes too long. What is drawn already stays, and it says why it isn't finished."""
    wide, spec = BOX | {"sizes": [BOX["sizes"][0] | {"value": 100, "min": 100}]}, RequirementsSpec(vehicle_type="object")
    left: list = [wide]

    def reply(messages, info):
        if "cant" in info.output_tools[0].parameters_json_schema["properties"]:
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"parts": []})])
        if not left:
            raise RuntimeError("Claude Code says: You've hit your weekly limit")
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, left.pop(0))])

    thing = invent.draw("a box", Wish(), FunctionModel(reply), spec).drawn
    assert thing.sizes[0].value == 100 and "weekly limit" in spec.assumptions_made[0]
    with pytest.raises(RuntimeError, match="weekly limit"):  # nothing is drawn yet, so there is nothing to keep
        invent.draw("a box", Wish(), FunctionModel(reply), spec)


def test_stop_still_stops_a_correction():
    left: list = [BOX | {"sizes": [BOX["sizes"][0] | {"value": 100, "min": 100}]}]

    def reply(messages, info):
        if "cant" in info.output_tools[0].parameters_json_schema["properties"]:
            return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {"parts": []})])
        if not left:
            raise doing.Stopped
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, left.pop(0))])

    with pytest.raises(doing.Stopped):
        invent.draw("a box", Wish(), FunctionModel(reply))


def test_a_part_without_a_price_or_weight_is_not_free():
    from bonkbuild.schemas import Constraints
    from bonkbuild.things.build import judge
    from bonkbuild.things.paper import report

    bare = {k: v for k, v in BOX["pieces"][1].items() if k not in ("usd", "grams", "part", "url")}
    spec = RequirementsSpec(vehicle_type="object", constraints=Constraints(max_budget_usd=50), object=Wish(drawn=Thing.model_validate(BOX | {"pieces": [BOX["pieces"][0], bare]})))
    b = judge(spec)
    by = {c.id: c for c in b.checks}
    assert by["gaps"].status == "WARN" and "price of the Bearing" in by["gaps"].detail and "weight of the Bearing" in by["gaps"].detail
    assert by["budget"].status == "WARN" and "at least $" in b.summary and "at least $" in report(b)


def test_a_motor_that_drives_gets_its_numbers_from_the_data_sheet(monkeypatch):
    shops = [{"No-load speed @ 6V": "100 rpm", "No-load speed @ 12V": "200 rpm", "Stall torque @ 12V": "10 kg·cm", "Stall current @ 12V": "2 A",
              "No-load current @ 12V": "0.1 A"},  # Pololu
             {"No-Load Speed @ 12VDC": "200 RPM", "Stall Torque @12VDC": "10 kg.cm (139 oz-in)", "Stall Current @12VDC": "2.0A", "No-Load Current @12VDC": "100mA",
              "No-Load Speed @ 12VDC (Theoretical)": "230 RPM"},  # goBILDA
             {"Speed (No Load @ 12VDC)": "200 rpm", "Torque (Stall @ 12VDC)": "139 oz-in (10 kgf-cm)", "Current (Stall @ 12VDC)": "2A",
              "Current (No Load @ 12VDC)": "0.1A"}]  # ServoCity  # fmt: skip
    for specs in shops:
        motor = Item(id="m", name="M", kind="gearmotor", grams=94, usd=45, specs=specs)
        got = invent._geared(motor, 9.0)
        assert (got["rpm"], got["amps"], got["idle"]) == (150, 1.5, 0.1) and got["nm"] == pytest.approx(0.7355, rel=0.002), specs
    assert invent._geared(motor, None) == {} and invent._geared(Item(id="s", name="S", kind="servo", specs=shops[0]), 9) == {}
    monkeypatch.setattr(invent, "get", {"m": motor}.get)
    pieces = [{"id": i, "label": i, "make": "buy", "part": i, "shapes": [{"kind": "cylinder", "d": 25, "h": 9}]} for i in ("m",)]
    drawn = {"name": "F", "sizes": [{"id": "cells", "label": "Cells", "value": 3}], "pieces": pieces,
             "ground": {"wheels": [{"piece": "m", "motor": "m", "volts": "cells * 4", "rpm": 1, "nm": 1}]}}  # fmt: skip
    thing, bad = invent.fill(Thing.model_validate(drawn))
    assert thing.ground.wheels[0].rpm == 200 and not bad
    drawn["sizes"][0]["value"] = 6
    assert "is a motor for 12 V and gets 24 V" in invent.fill(Thing.model_validate(drawn))[1][0]
    drawn["ground"]["wheels"][0]["volts"] = "cels * 4"
    assert invent.fill(Thing.model_validate(drawn))[0].ground.wheels[0].rpm == 1


def test_a_correction_can_change_how_it_flies_and_drives():
    was = Thing.model_validate({"name": "F", "pieces": [{"id": "p", "label": "P", "shapes": [{"kind": "ball", "d": 9}]}], "air": {"wings": ["p"], "speed": 5}})
    now = invent.fixed(was, invent.Fix.model_validate({"air": {"wings": ["p"], "speed": 9}, "ground": {"wheels": [{"piece": "p"}]}}))
    assert now.air.speed == 9 and now.ground.wheels[0].piece == "p" and invent.fixed(now, invent.Fix()) == now


def test_a_motor_that_flies_gets_its_numbers_from_the_data_sheet(monkeypatch):
    prop = Item(id="p", name="P", kind="propeller", specs={"Diameter": "10 in", "Pitch": "4.7 in", "Blades": "3"}, size_mm=[254, 254, 10], grams=9, usd=3)
    motor = Item(id="m", name="M", kind="bldc", grams=94, usd=45,
                 specs={"KV": "950 KV", "Internal Resistance": "38±2mΩ", "Idle Current (10V)": "1.8A", "Peak Current (180s)": "45A"})  # fmt: skip
    monkeypatch.setattr(invent, "get", {"p": prop, "m": motor}.get)
    pieces = [{"id": i, "label": i, "make": "buy", "part": i, "shapes": [{"kind": "cylinder", "d": 254, "h": 9}]} for i in ("p", "m")]
    rotor = {"piece": "p", "motor": "m", "d": 200, "pitch": 100, "volts": 14.4, "kv": 1}
    thing, bad = invent.fill(Thing.model_validate({"name": "F", "pieces": pieces, "air": {"rotors": [rotor]}}))
    r = thing.air.rotors[0]
    assert not bad and (r.d, r.pitch, r.kv, r.ohm, r.idle, r.amps, r.volts, r.blades) == (254, 119.4, 950, 0.038, 1.8, 45, 14.4, 3)


def test_a_number_nobody_asked_for_is_not_called_the_users():
    """A tricopter failed for `the 10 min you asked for`. The user had named no time."""
    def says(words, **kw):
        goal = {"label": "Hover time", "value": 6.8, "at_least": 10, "unit": "min"} | kw
        t = Thing.model_validate(BOX | {"goals": [goal], "asks": [{"id": "a1", "words": words, "by": "Hover time"}]})
        return next(x for x in invent.wrong(t, Wish(drawn=t), first=False) if "Hover time" in x) if not kw else invent.work(Wish(drawn=t)).checks[0].status

    assert "it should be at least 10 min" in says("films while flying") and "`target: true`" in says("films while flying")
    assert "you want at least 10 min" in says("flies for 10 minutes") and "target" not in says("flies for 10 minutes")
    assert says("films while flying", target=True) == "WARN"


def test_a_request_that_is_a_whole_sentence_loses_its_full_stop():
    ask = {"id": "a1", "words": "Add a pin.", "by": "body", "how": "It has one."}
    t = Thing.model_validate(BOX | {"asks": [ask]})
    b = solve(RequirementsSpec(vehicle_type="object", object=Wish(drawn=t)))
    assert b.thing.asks[0]["words"] == "Add a pin"


def test_words_that_the_sums_contradict_come_back():
    """Both stood in drawings that a model made: a boat that `rights itself` though it stays over from 45°, and 25 W of heat beside a sum with 17."""
    pieces = [
        {"id": "hull", "label": "Hull", "shapes": [{"kind": "box", "size": [200, 100, 50]}, {"do": "cut", "kind": "box", "size": [195, 95, 50], "at": [0, 0, 2.5]}]},
        {"id": "bat", "label": "Battery", "make": "buy", "grams": 200, "usd": 20, "shapes": [{"kind": "box", "size": [60, 30, 20]}], "at": [[0, 0, 3, 0, 0, 0]]},
    ]  # fmt: skip
    goal = {"label": "Stability", "value": "all_gm", "at_least": 5, "unit": "mm"}

    def says(why, how="", **kw):
        ask = {"id": "e1", "words": "Heat in the hull", "by": "Stability", "how": how}
        t = Thing.model_validate({"name": "Boat", "pieces": pieces, "water": {"hull": ["hull"]}, "goals": [goal | {"why": why}], "asks": [ask], "stands": False} | kw)
        return invent.untrue(t, invent.work(Wish(drawn=t)))

    assert "Goal `Stability` says that it rights itself, but tipped to" in says("The battery lies low, so the boat rights itself after a roll.")[0]
    assert not says("The battery lies low. It doesn't right itself. Whether it comes back up by itself is open.")
    heat = {"housing": ["hull"], "watts": 17}
    assert "`e1` counts with 25 W of heat, but `heat` has 17 W" in says("", "25 W assumed at hardest use.", heat=heat)[0]
    assert not says("", "17 W assumed at hardest use.", heat=heat)
    back = {"label": "Rights itself", "value": "all_back", "at_least": 180, "unit": "°"}
    w = invent.work(Wish(drawn=Thing.model_validate({"name": "Boat", "pieces": pieces, "water": {"hull": ["hull"]}, "goals": [back], "stands": False})))
    assert next(c for c in w.checks if c.id == "goal_0").status == "FAIL"


def test_words_with_an_old_size_come_back():
    """A cart stood on "six 180 mm wheels" in its text, and on wheels of 200 mm in its drawing."""
    def says(about, **more):
        size = {"id": "wd", "label": "Wheel diameter", "value": 200, "min": 150, "max": 220}
        piece = {"id": "wheel", "label": "Wheel", "shapes": [{"kind": "cylinder", "d": "wd", "h": 40}]}
        t = Thing.model_validate({"name": "Cart", "about": about, "sizes": [size], "pieces": [piece], "stands": False} | more)
        return invent.untrue(t, invent.work(Wish(drawn=t)))

    assert "says 180 mm wheels" in says("A frame on six 180 mm wheels.")[0]
    assert not says("A frame on six 200 mm wheels, 40 mm wide, for a door of 800 mm width.")


def test_a_size_that_was_given_is_not_close():
    goal = {"label": "Carries", "value": "kg", "at_least": 15, "unit": "kg"}
    t = Thing.model_validate(BOX | {"sizes": [*BOX.get("sizes", []), {"id": "kg", "label": "Load", "value": 15, "min": 1, "max": 40, "unit": "kg"}], "goals": [goal]})
    c = next(c for c in invent.work(Wish(drawn=t)).checks if c.id == "goal_0")
    assert c.status == "PASS" and "never exact" not in c.detail
    t = t.model_copy(update={"goals": [t.goals[0].model_copy(update={"value": "kg * 1.01"})]})
    assert next(c for c in invent.work(Wish(drawn=t)).checks if c.id == "goal_0").status == "WARN"


RACK = {
    "name": "Rack",
    "about": "Fins of 4 mm plate hold a wheel. It weighs {all_grams / 1000} kg and {strange} stays.",
    "sizes": [{"id": "t", "label": "Fin", "value": 4, "min": 3, "max": 6, "tune": True}, {"id": "long", "label": "Length", "value": 600, "min": 300, "max": 800}],
    "pieces": [
        {"id": "rail", "label": "Rail", "make": "cut", "material": "steel", "shapes": [{"kind": "box", "size": [500, 80, 8]}], "note": "Plate of 8 mm."},
        {"id": "fin", "label": "Fin", "make": "cut", "material": "steel", "shapes": [{"kind": "box", "size": ["long", 180, "t"]}],
         "at": [[0, "40 + long / 2", 90, 90, 0, 90]], "note": "Laser-cut, 4 mm."},
    ],
    "joins": [{"label": "Fin to rail", "how": "weld", "kg": 20, "piece": "fin", "wall": "t", "high": 80}],
    "steps": ["Cut the fin from {t} mm plate. Weld it on, {long / 2} mm out."],
    "care": ["It weighs {all_grams / 1000} kg."],
    "stands": False,
}  # fmt: skip


def test_a_plate_that_nothing_pushes_sideways():
    """A model drew a rack that held bikes up between plates of 3 mm, 660 mm long. A bike that leans on one with 10 kg bends it for good."""
    def says(**more):
        t = Thing.model_validate(RACK | more)
        return invent.leans(t, invent.work(Wish(drawn=t)))

    assert "sideways: `fin` (4 mm thick, 600 mm long). " in says()[0]
    lean = {"kg": 15, "label": "A bike leans", "piece": "fin", "how": "arm", "aside": True, "held": [2, 41, 90], "pulls": [2, 600, 90]}
    assert not says(loads=[lean])
    t = Thing.model_validate(RACK | {"loads": [lean]})
    assert next(c for c in invent.work(Wish(drawn=t)).checks if c.id == "hold_0").status == "FAIL"
    lying = [RACK["pieces"][0], RACK["pieces"][1] | {"at": [[0, 400, 0, 0, 0, 90]]}]
    assert not says(pieces=lying)


def test_texts_follow_the_sizes():
    from bonkbuild.things.build import steps
    from bonkbuild.things.tune import _reworded

    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(RACK)))
    b = solve(spec)
    kg = f"{b.physics['grams'] / 1000:.3g}" if "grams" in b.physics else ""
    assert b.thing.about.endswith("kg and {strange} stays.") and "{all" not in b.thing.about and kg in b.thing.about
    assert steps(b)[-1]["title"] == "Cut the fin from 4 mm plate" and steps(b)[-1]["text"] == "Weld it on, 300 mm out."
    assert "{" not in next(c for c in b.checks if c.id == "care_0").detail
    thin = Thing.model_validate(RACK | {"sizes": [RACK["sizes"][0] | {"value": 3}, RACK["sizes"][1]]})
    t = _reworded(spec.model_copy(update={"object": Wish(drawn=thin)}), {"t": (4, 3)}).object.drawn
    assert t.about.startswith("Fins of 3 mm plate") and t.pieces[1].note == "Laser-cut, 3 mm." and t.pieces[0].note == "Plate of 8 mm."
    same = _reworded(spec.model_copy(update={"object": Wish(drawn=thin)}), {"t": (8, 3)}).object.drawn
    assert same.pieces[0].note == "Plate of 8 mm."  # the rail still has that


def test_what_an_expert_added_is_not_what_the_user_said():
    """A cart for 15 kg of firewood had "a bed of about 40 cm" that "the user asked for". Nobody had."""
    asks = [{"id": "a1", "words": "carries 15 kg up a 15 degree ramp", "by": "Carries"}, {"id": "e1", "words": "Bed of 40 by 30 cm", "expert": True, "by": "long"}]

    def says(why, limit=30):
        goal = {"label": "Carries", "value": 40, "at_least": limit, "unit": "kg", "why": why}
        t = Thing.model_validate(RACK | {"asks": asks, "goals": [goal]})
        return invent.untrue(t, w := invent.work(Wish(drawn=t))), next(c.detail for c in w.checks if c.id == "goal_0")

    assert says("The user asked for a bed of about 40 cm.")[0][0].startswith("Goal `Carries`: says that the user gave a number")
    assert says("It is above your 300-400 mm.")[0] and not says("A bed of about 40 cm is our own figure.")[0]
    assert not says("The user asked for 15 kg, and gave no speed (f2).")[0] and not says("The user gave no speed.")[0]
    assert "it should be at least 30 kg" in says("")[1] and "you want at least 15 kg" in says("", 15)[1]
    assert "you want at least 15,000 kg" in says("", 15000)[1]  # the same in another unit
