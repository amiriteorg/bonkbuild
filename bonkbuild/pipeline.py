"""Goal in, build out. The language model steps are optional; without them the built-in reader and report are used."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .db import PartsDB, default_db
from .export import files
from .intake import parse_goal
from .report import markdown
from .schemas import RequirementsSpec, VerifiedBuild
from .solver import solve


@dataclass
class Result:
    spec: RequirementsSpec
    builds: list[VerifiedBuild]
    report: str
    notes: list[str] = field(default_factory=list)

    @property
    def best(self) -> VerifiedBuild:
        return self.builds[0]


def run(goal: str, db: PartsDB | None = None, *, llm: bool = False, model: Any = None, exclude: list[str] = ()) -> Result:
    db, notes = db or default_db(), []
    if llm:
        from .agents import Unusable, audit, intake

        try:
            spec = intake(goal, model)
        except Unusable as e:
            spec = parse_goal(goal)
            notes.append(f"The language model gave no usable answer ({e}), so the built-in reader read the goal.")
    else:
        spec = parse_goal(goal)
    builds = solve(spec, db, exclude=list(exclude))
    report = markdown(builds[0])
    if llm:
        words = audit(builds[0], model)
        if words:
            report = f"{words.strip()}\n\n---\n\n{report}"
        else:
            notes.append("The language model wrote numbers that aren't in the build, so its text was dropped.")
    return Result(spec, builds, report, notes)


def done(spec: RequirementsSpec) -> Result:
    """For a request that is read already."""
    builds = solve(spec, default_db())
    return Result(spec, builds, markdown(builds[0]), [])


def save(r: Result, folder: Path, db: PartsDB | None = None) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name, text in (files(r.best, db) | {"report.md": r.report}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
        out.append(folder / name)
    if r.best.thing and r.best.status == "FEASIBLE" and r.best.spec.object:
        from .things import solids

        if solids.there():
            (folder / "thing.step").write_text(solids.step(r.best.spec.object)[0], encoding="utf-8")
            out.append(folder / "thing.step")
    return out
