"""Loads parts_db/**/*.yaml into typed Part objects. Fails loudly on anything malformed."""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

import yaml

from . import frame
from .schemas import Part


def default_dir() -> Path:
    env = os.environ.get("BONKBUILD_PARTS")
    if env:
        return Path(env)
    here = Path(__file__).resolve().parent
    repo = here.parent / "parts_db"
    return repo if repo.is_dir() else here / "_data" / "parts_db"


class PartsDB:
    def __init__(self, parts: list[Part]):
        self.parts = {p.id: p for p in parts}
        if len(self.parts) != len(parts):
            ids = [p.id for p in parts]
            raise ValueError(f"duplicate part ids: {sorted({i for i in ids if ids.count(i) > 1})}")
        for p in parts:  # cross references must resolve
            refs = [getattr(p.s, "motors", None)] if p.category == "chassis" else []
            refs += getattr(p.s, "ground", []) + getattr(p.s, "platforms", [])
            for r in refs:
                if isinstance(r, str) and r not in self.parts:
                    raise ValueError(f"{p.id}: refers to unknown part {r!r}")

    def of(self, category: str) -> list[Part]:
        """Buildable parts: priced and weighed. The rest are listed by `incomplete()`."""
        return [p for p in self.parts.values() if p.category == category and self.complete(p)]

    @staticmethod
    def complete(p: Part) -> bool:
        return p.price_usd is not None and p.mass_g is not None

    def incomplete(self) -> list[Part]:
        return [p for p in self.parts.values() if not self.complete(p)]

    def __getitem__(self, part_id: str) -> Part:
        if part_id not in self.parts and (made := frame.by_id(part_id)):
            return made
        return self.parts[part_id]

    def __len__(self) -> int:
        return len(self.parts)


def load_dir(path: Path | str | None = None) -> PartsDB:
    root = Path(path) if path else default_dir()
    files = sorted(root.rglob("*.yaml"))
    if not files:
        raise FileNotFoundError(f"no parts found in {root}")
    parts = []
    for f in files:
        try:
            part = Part.model_validate(yaml.safe_load(f.read_text(encoding="utf-8")))
        except Exception as e:
            raise ValueError(f"{f.relative_to(root)}: {e}") from e
        if f.stem != part.id or f.parent.name != part.category:
            raise ValueError(f"{f.relative_to(root)}: expected {part.category}/{part.id}.yaml")
        parts.append(part)
    return PartsDB(parts)


@cache
def default_db() -> PartsDB:
    return load_dir()
