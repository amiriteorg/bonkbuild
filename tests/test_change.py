"""Something different in a thing that is there already, with stand-in models: only what was asked for may change."""

import json

import pytest

pytest.importorskip("pydantic_ai")
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from bonkbuild import agents, cli, invent, pipeline
from bonkbuild.schemas import RequirementsSpec
from bonkbuild.things.model import Thing, Wish

from .test_design import CAR, SKETCH
from .test_invent import BOX

HAVE = BOX | {"asks": [{"id": "a1", "words": "at most 80 mm", "by": "Outside width"}, {"id": "a2", "words": "with a bearing", "by": "roller"}]}
LONGER = {"sizes": [BOX["sizes"][0] | {"value": 75}], "asks": [{"id": "c3", "words": "75 mm wide", "by": "w"}]}


def stand_in(plan, *answers):
    seen, left = [], list(answers)

    def reply(messages, info):
        fields = info.output_tools[0].parameters_json_schema["properties"]
        said = str(messages[-1])
        kind = "plan" if "cant" in fields else "circuit" if "devices" in fields else "program" if "main" in fields else "fix" if "gone" in fields else "other"
        seen.append((kind, said))
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, plan if kind == "plan" else left.pop(0))])

    m = FunctionModel(reply)
    m.seen = seen
    return m


def test_only_what_was_asked_for_changes():
    thing = Thing.model_validate(HAVE)
    m = stand_in({"asks": [{"id": "a1", "words": "75 mm wide"}, {"id": "a2", "words": "in gold"}]}, LONGER)
    new = invent.change("a sensor box", "Make it 75 mm wide", Wish(drawn=thing), m).drawn
    assert [k for k, _ in m.seen] == ["plan", "fix"] and "Make it 75 mm wide" in m.seen[1][1]
    assert new.sizes[0].value == 75 and new.pieces == invent.fill(thing)[0].pieces and new.goals == thing.goals
    assert [(a.id, a.words) for a in new.asks] == [("a1", "at most 80 mm"), ("a2", "with a bearing"), ("c3", "75 mm wide")]  # nobody said gold


def test_what_isnt_wanted_any_more_goes():
    thing = Thing.model_validate(HAVE)
    fix = {"gone": ["roller"], "asks": [{"id": "c3", "words": "no bearing", "by": "body"}]}
    new = invent.change("a sensor box", "no bearing", Wish(drawn=thing), stand_in({"asks": [{"id": "a1", "words": "no bearing"}], "replaced": ["a2"]}, fix)).drawn
    assert [p.id for p in new.pieces] == ["body"] and [a.id for a in new.asks] == ["a1", "c3"]


def test_a_second_change_never_uses_the_name_of_an_earlier_one(monkeypatch):
    facts = [{"id": i, "says": i, "quote": f"{i} is 5 mm", "url": f"https://example.org/{i}"} for i in ("f1", "n3")]
    old = Thing.model_validate(HAVE | {"asks": [HAVE["asks"][0], {"id": "c3", "words": "no feet", "by": "body"}], "sources": facts})
    monkeypatch.setattr(invent, "study", lambda *_: [invent.Source(id="f1", says="new", quote="It is 7 mm", url="https://example.org/new")])
    m = stand_in({"asks": [{"id": "a1", "words": "75 mm wide"}], "questions": ["How wide is a hand?"]}, LONGER, LONGER, LONGER, LONGER, LONGER, LONGER)
    new = invent.change("a sensor box", "75 mm wide", Wish(drawn=old), m).drawn
    assert len({a.id for a in new.asks}) == len(new.asks) == 3 and {a.words for a in new.asks} == {"at most 80 mm", "no feet", "75 mm wide"}
    assert len({s.id for s in new.sources}) == len(new.sources) == 3


def test_what_the_change_breaks_goes_back_to_it():
    thing = Thing.model_validate(HAVE)
    m = stand_in({"asks": [{"id": "a1", "words": "wider"}]}, {"sizes": [BOX["sizes"][0] | {"value": 100}], "asks": [{"id": "c3", "words": "wider", "by": "w"}]}, {"sizes": [BOX["sizes"][0] | {"value": 79}]})
    new = invent.change("a sensor box", "wider", Wish(drawn=thing), m).drawn
    assert new.sizes[0].value == 79 and "at most 80" in m.seen[2][1]


def test_a_ready_thing_and_the_sizes_that_were_set():
    m = stand_in({"asks": [{"id": "a1", "words": "for M4 bolts"}]}, {"about": "A hook for M4 bolts.", "asks": [{"id": "c1", "words": "for M4 bolts", "by": "hook"}]})
    wish = Wish(ready="hook", own={"reach": 55}, plastic="petg")
    new = invent.change("a hook", "for M4 bolts", wish, m)
    size = {s.id: s for s in new.drawn.sizes}["reach"]
    assert new.ready is None and new.own == {} and size.value == 55 and not size.tune and new.drawn.about == "A hook for M4 bolts."
    assert all(p.material == "petg" for p in new.drawn.pieces if p.make == "print")


def test_circuit_and_program_change_only_when_they_have_to():
    thing = Thing.model_validate(HAVE | {"circuit": CAR, "program": {"main": SKETCH}})
    ids = [{"id": d["id"], "label": d["label"], "make": "buy", "grams": 5, "usd": 1, "shapes": [{"kind": "box", "size": [8, 8, 4]}], "at": [[100 + 12 * i, 0, 0, 0, 0, 0]]} for i, d in enumerate(CAR["devices"])]
    thing = thing.model_copy(update={"pieces": Thing.model_validate(HAVE | {"pieces": [*HAVE["pieces"], *ids]}).pieces})
    new = invent.change("a car", "75 mm wide", Wish(drawn=thing), stand_in({"asks": []}, LONGER)).drawn
    assert new.circuit == thing.circuit and new.program == thing.program
    other = json.loads(json.dumps(CAR))
    other["notes"] = ["Now with thicker wires."]

    left = {"circuit": [other], "program": [{"main": SKETCH + "// new\n"}], "fix": [LONGER]}
    seen = []

    def reply(messages, info):
        fields = info.output_tools[0].parameters_json_schema["properties"]
        kind = "plan" if "cant" in fields else "circuit" if "devices" in fields else "program" if "main" in fields else "fix"
        seen.append((kind, str(messages[-1])))
        args = {"asks": [], "circuit": True} if kind == "plan" else left[kind][0]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, args)])

    new = invent.change("a car", "75 mm wide", Wish(drawn=thing), FunctionModel(reply)).drawn
    assert new.circuit.notes == ["Now with thicker wires."] and new.program.main.endswith("// new\n")
    said = {k: s for k, s in seen}
    assert "The circuit it has now" in said["circuit"] and "The program it has now" in said["program"]


def test_a_new_limit_counts_from_now_on():
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(HAVE)))
    new = agents.change("a sensor box", "75 mm wide, under $30", spec, stand_in({"asks": [{"id": "a1", "words": "75 mm wide"}]}, LONGER, LONGER, LONGER, LONGER, LONGER, LONGER, LONGER))
    assert new.constraints.max_budget_usd == 30 and spec.constraints.max_budget_usd is None
    with pytest.raises(ValueError, match="Change the goal"):
        agents.change("a drone", "faster", RequirementsSpec(vehicle_type="multirotor"))


def test_what_shouldnt_be_built_isnt_changed_into():
    with pytest.raises(invent.Refused, match="weapon"):
        invent.change("a box", "that explodes", Wish(drawn=Thing.model_validate(HAVE)), stand_in({"cant": "That is a weapon."}))


def test_from_the_page_and_from_the_command_line(monkeypatch, tmp_path, capsys):
    m = stand_in({"asks": [{"id": "a1", "words": "75 mm wide"}]}, LONGER, {"asks": []}, LONGER)
    monkeypatch.setattr(agents, "change", lambda goal, words, spec, model=None, real=agents.change: real(goal, words, spec, m))
    monkeypatch.setattr(agents.models, "known", lambda name: True)
    spec = RequirementsSpec(vehicle_type="object", object=Wish(drawn=Thing.model_validate(HAVE)))
    ask = {"op": "change", "goal": "a box", "words": "75 mm wide", "spec": spec.model_dump(mode="json"), "model": "claude"}
    assert agents.handle(ask)["spec"]["object"]["drawn"]["sizes"][0]["value"] == 75
    with pytest.raises(ValueError, match="Say what should be different"):
        agents.handle(ask | {"words": " "})
    pipeline.save(pipeline.done(spec), tmp_path / "a")
    m = stand_in({"asks": [{"id": "a1", "words": "75 mm wide"}]}, LONGER)
    monkeypatch.setattr(agents, "change", lambda goal, words, spec, model=None: spec.model_copy(update={"object": invent.change(goal, words, spec.object, m)}))
    assert cli.main(["change", str(tmp_path / "a"), "75 mm wide", "-o", str(tmp_path / "b"), "--model", "claude"]) == 0
    assert json.loads((tmp_path / "b" / "thing.json").read_text())["sizes"][0]["value"] == 75
    assert cli.main(["change", str(tmp_path / "a"), "75 mm wide", "-o", str(tmp_path / "b"), "--model", "claude"]) == 2
