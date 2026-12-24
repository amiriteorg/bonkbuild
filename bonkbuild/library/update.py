"""Reads the sources again and writes library/<source>.jsonl, or fetches the lists that the weekly job of the project has made."""

from __future__ import annotations

import datetime
import json
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from inspect import signature
from pathlib import Path

from .find import folder, forget, mine, read, sources
from .item import Item

READY = "https://raw.githubusercontent.com/amiriteorg/bonkbuild/library/library/"
SOURCES = (
    *("standards", "jlc", "pololu", "gobilda", "tmotor", "dynamixel", "apc", "boards", "gensace", "iflight", "cubemars", "samesky", "servocity"),
    *("profiles", "fasteners", "motedis", "dfrobot", "springs", "magnets", "cells", "carbon", "solar", "thobby", "bluerobotics"),
)
# Days between two visits. These take a page for every part, so once a month is enough. Others: 6
EVERY = dict.fromkeys(("pololu", "gobilda", "tmotor", "gensace", "iflight", "cubemars", "samesky", "servocity"), 27)
EVERY |= dict.fromkeys(("motedis", "dfrobot", "springs", "magnets", "cells", "carbon", "solar", "thobby", "bluerobotics"), 27)
LOSS = 0.7  # a source that suddenly has far fewer parts has changed its pages, so the old list stays


def write(id: str, name: str, items: list[Item], out: Path) -> Path:
    seen: dict[str, Item] = {}
    for i in items:
        seen.setdefault(i.id, i)
    from .sources import LINKS

    out.mkdir(parents=True, exist_ok=True)
    head = {"id": id, "name": name, "url": LINKS[id], "checked": datetime.date.today().isoformat(), "parts": len(seen)}
    path = out / f"{id}.jsonl"
    path.write_text("\n".join([json.dumps(head, ensure_ascii=False), *(seen[k].line() for k in sorted(seen))]) + "\n", encoding="utf-8")
    return path


def collect(ids: list[str], out: Path | None = None, keep: Path | None = None, say: Callable[[str], None] = print) -> int:
    """0 when every source could be read. A source that fails keeps its old list. They are read side by side, each at its own slow pace."""
    from .sources import ALL
    from .web import Web

    if unknown := set(ids) - set(ALL):
        raise ValueError(f"unknown source: {', '.join(sorted(unknown))}. There are {', '.join(ALL)}")
    out = out or folder()

    def one(id: str) -> int:
        extra = {"say": lambda text: say(f"{id}: {text}"), "folder": keep or mine()}
        try:
            name, items = ALL[id](Web(keep=keep), **{k: v for k, v in extra.items() if k in signature(ALL[id]).parameters})
            old = read(out / f"{id}.jsonl")[0]["parts"] if (out / f"{id}.jsonl").exists() else 0
            if len(items) < old * LOSS:
                raise ValueError(f"only {len(items)} parts, and there were {old}. The pages may have changed")
        except Exception as e:  # one source must not stop the others
            say(f"{id}: kept the old list. {type(e).__name__}: {e}")
            return 1
        write(id, name, items, out)
        say(f"{id}: {len(items)} parts")
        return 0

    with ThreadPoolExecutor(16) as pool:
        bad = sum(pool.map(one, ids or list(ALL)))
    forget()
    return bad


def due() -> list[str]:
    """The sources that haven't been read for a while."""
    from .sources import ALL

    read_on = {s["id"]: s["checked"] for s in sources()}
    today = datetime.date.today()
    return [id for id in ALL if read_on.get(id, "") <= (today - datetime.timedelta(days=EVERY.get(id, 6))).isoformat()]


def freshen(days: int = 7) -> None:
    """Gets the newest lists when the ones here are older than a week. `BONKBUILD_OFFLINE=1` turns that off."""
    old = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()
    tried = mine() / "tried"
    if os.environ.get("BONKBUILD_OFFLINE") or all(s["checked"] > old for s in sources() if s["id"] in SOURCES):
        return
    if tried.exists() and tried.read_text(encoding="utf-8").strip() == datetime.date.today().isoformat():
        return  # once a day is enough when there is nothing newer
    mine().mkdir(parents=True, exist_ok=True)
    tried.write_text(datetime.date.today().isoformat(), encoding="utf-8")
    fetch(lambda _: None)


def fetch(say: Callable[[str], None] = print) -> int:
    """The newest lists of the project, into the user's own folder. They only count when they are newer."""
    from .web import Web

    web, bad = Web(wait=0.2), 0
    for id in SOURCES:
        try:
            data = web.get(f"{READY}{id}.jsonl")
            mine().mkdir(parents=True, exist_ok=True)
            new = mine() / f"{id}.new"
            new.write_bytes(data)
            head, items = read(new)
            if head["id"] != id or len(items) != head["parts"]:
                raise ValueError("the list isn't whole")
            new.replace(mine() / f"{id}.jsonl")
            say(f"{id}: {len(items)} parts, checked {head['checked']}")
        except Exception as e:
            say(f"{id}: kept what is here. {type(e).__name__}: {e}")
            bad += 1
    forget()
    return bad
