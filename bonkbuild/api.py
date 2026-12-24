"""One function for every front end: the local server and the in-browser engine both call handle()."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .db import default_db
from .export import files
from .functions import catalogue
from .intake import parse_goal
from .library.buy import part, ready_made
from .looks import scene
from .report import verdict
from .schemas import RequirementsSpec, VerifiedBuild
from .solver import rebuild, solve
from .steps import as_data
from .things.ready import all_ready

MAX_GOAL = 2000


def _build(b: VerifiedBuild) -> dict[str, Any]:
    return b.model_dump(mode="json", exclude={"spec"}) | {"verdict": verdict(b)}


def handle(req: dict[str, Any]) -> dict[str, Any]:
    """{"op": "solve", "goal": str | "spec": {...}, "exclude": [ids]}  or  {"op": "files" | "model" | "step", "spec", "key"}."""
    if not isinstance(req, dict):
        raise ValueError("send a JSON object")
    db, op = default_db(), req.get("op")
    if op == "solve":
        if "spec" in req:
            spec, sold = RequirementsSpec.model_validate(req["spec"]), False
        else:
            goal = str(req.get("goal", "")).strip()
            if not goal:
                raise ValueError("Say what the machine should do.")
            spec, sold = parse_goal(goal[:MAX_GOAL]), bool(part(goal[:MAX_GOAL])[0])
        exclude = [str(x) for x in req.get("exclude", [])]
        builds = solve(spec, db, exclude=exclude)
        return {"spec": spec.model_dump(mode="json"), "builds": [_build(b) for b in builds], "parts_known": len(db), "sold": sold}
    if op == "files":
        spec = RequirementsSpec.model_validate(req["spec"])
        return {"files": files(rebuild(spec, list(req["key"]), db), db)}
    if op == "model":
        spec = RequirementsSpec.model_validate(req["spec"])
        b = rebuild(spec, list(req["key"]), db)
        return {"model": scene(b, db), "steps": as_data(b, db)}
    if op == "step":
        from .things import solids

        spec = RequirementsSpec.model_validate(req["spec"])
        if not spec.object or rebuild(spec, list(req["key"]), db).status != "FEASIBLE":
            raise ValueError("A STEP file comes once every check passes.")
        text, flat, out = solids.step(spec.object)
        return {"text": text, "flat": flat, "out": out}
    if op == "things":
        return {"things": sorted(({"id": r.id, "name": r.thing.name, "new": r.thing.new} for r in all_ready().values()), key=lambda r: r["name"])}
    if op == "find":
        from .library.find import page

        return page(str(req.get("q", ""))[:200], str(req.get("kind", "")))
    if op == "buy":
        return {"items": ready_made(str(req.get("q", ""))[:MAX_GOAL])}
    if op == "functions":
        return catalogue()
    raise ValueError(f"unknown op {op!r}")


def handle_json(text: str, handle: Callable[[dict[str, Any]], dict[str, Any]] = handle) -> str:
    try:
        return json.dumps({"ok": True, **handle(json.loads(text))})
    except (ValueError, KeyError, TypeError, RuntimeError) as e:
        return json.dumps({"ok": False, "error": str(e)})
