"""What was checked on this computer: that a quote is on its page, that a program compiles. A link can claim that too, but only this file says so."""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path
from typing import Any

MOST = 4000


def _file() -> Path:
    from .library.find import mine

    return mine().parent / "proofs.json"


def _all() -> dict[str, str]:
    try:
        return json.loads(_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _key(kind: str, data: Any) -> str:
    return hashlib.sha256(json.dumps([kind, data], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:32]


def put(kind: str, data: Any, say: str = "") -> None:
    now = _all()
    now[_key(kind, data)] = f"{datetime.date.today().isoformat()} {say}".strip()
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(dict(list(now.items())[-MOST:]), ensure_ascii=False), encoding="utf-8")


def get(kind: str, data: Any) -> tuple[str, str] | None:
    """(the day, what was found), or None when it wasn't checked here."""
    if not (line := _all().get(_key(kind, data))):
        return None
    day, _, say = line.partition(" ")
    return day, say
