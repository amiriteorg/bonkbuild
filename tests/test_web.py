"""The hosted page ships a design that was finished ahead of time. It has to belong to the machine shown first."""

from __future__ import annotations

import json
from pathlib import Path

from bonkbuild.api import handle

WEB = Path(__file__).resolve().parents[1] / "web"


def test_the_finished_example_is_the_first_example() -> None:
    goal = json.loads((WEB / "examples.json").read_text(encoding="utf-8"))[0]["goal"]
    r = handle({"op": "solve", "goal": goal})
    done = json.loads((WEB / "finished" / "design.json").read_text(encoding="utf-8"))
    assert (done["vehicle_type"], done["key"]) == (r["spec"]["vehicle_type"], r["builds"][0]["key"]), "run scripts/build_finished.py"
    assert {c["result"] for c in done["checks"]} == {"pass"} and not done["signed_by"]
    assert all((WEB / "finished" / Path(f).name).is_file() for f in done["files"])
