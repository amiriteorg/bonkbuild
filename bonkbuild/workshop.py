"""The design stage for the page: runs one design at a time in the background and answers how far it is.

Only the local server uses this. The in-browser engine has no KiCad, no compiler and no CAD kernel, so the hosted page
points to the installed version instead.
"""

from __future__ import annotations

import base64
import binascii
import importlib.util
import io
import os
import re
import tempfile
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from . import frame as fr
from . import models
from .agents import DEFAULT_MODEL
from .db import default_db
from .schemas import RequirementsSpec
from .solver import rebuild
from .steps import as_data

OUT = Path("bonkbuild-designs")  # `bonkbuild serve --out` changes it
PICTURES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
OPS = {"workshop", "design", "progress", "measure", "waive", "sign"}


@dataclass
class Job:
    folder: Path
    lines: list[str] = field(default_factory=list)
    error: str = ""
    design: Any = None
    model: dict[str, Any] | None = None


jobs: dict[str, Job] = {}
_one = threading.Lock()  # one design at a time: KiCad, the slicer and the simulators each want the whole computer


def installed() -> bool:
    return all(importlib.util.find_spec(m) for m in ("build123d", "numpy", "PIL"))


def _model(req: dict[str, Any]) -> str | None:
    """The language model that could look at a picture: the one chosen on the page, or the one set up for this program."""
    chosen = str(req.get("model") or os.environ.get("BONKBUILD_MODEL") or (DEFAULT_MODEL if os.environ.get("ANTHROPIC_API_KEY") else ""))
    return chosen if chosen and models.known(chosen) and importlib.util.find_spec("pydantic_ai") else None


def handle(req: dict[str, Any]) -> dict[str, Any]:
    op = req["op"]
    if op == "workshop":
        return _workshop(req)
    if op == "design":
        return _start(req)
    job = jobs.get(str(req.get("job")))
    if job is None:
        raise ValueError("The server was restarted, so it no longer knows this design. Its files are still in the folder.")
    if op != "progress":
        from .design import qa

        if job.design is None:
            raise ValueError("The design isn't finished yet.")
        if op == "measure":
            qa.measure(job.folder, str(req["test"]), str(req["value"]), str(req.get("by", "")))
        elif op == "waive":
            qa.waive(job.folder, str(req["check"]), str(req.get("by", "")), str(req.get("why", "")))
        else:
            qa.sign(job.folder, str(req.get("by", "")))
    return _progress(job)


def _workshop(req: dict[str, Any]) -> dict[str, Any]:
    """Can this machine be designed here, and which outside tools are missing?"""
    if not installed():
        return {"installed": False, "covers": False, "missing": [], "model": None}
    from .design import board, firmware, guard, kicad, sitl, slicer

    db = default_db()
    b = rebuild(RequirementsSpec.model_validate(req["spec"]), list(req["key"]), db)
    covers = board.design(b, db) is not None
    tools = [("KiCad", kicad.find()), ("PrusaSlicer", slicer.find())]
    if fr.read(b.key[0]):
        tools.append(("gmsh with scikit-fem", guard.there()))
    if b.vehicle_type == "multirotor":
        tools.append(("ArduPilot's simulator", importlib.util.find_spec("pymavlink") and sitl.find()))
    else:
        tools += [("PlatformIO", firmware.find()), ("MuJoCo", importlib.util.find_spec("mujoco"))]
    return {"installed": True, "covers": covers, "missing": [n for n, there in tools if not there], "model": (m := _model(req)) and models.reader(m)}


def _picture(x: Any, folder: Path, name: str) -> Path | None:
    if not x:
        return None
    suffix = Path(str(x["name"])).suffix.lower()
    if suffix not in PICTURES:
        raise ValueError(f"{Path(str(x['name'])).name}: use a PNG, JPEG, WebP or GIF")
    try:
        data = base64.b64decode(x["data"], validate=True)
    except binascii.Error as e:
        raise ValueError("The picture didn't arrive whole. Try again.") from e
    path = folder / (name + suffix)
    path.write_bytes(data)
    return path


def _start(req: dict[str, Any]) -> dict[str, Any]:
    if not installed():
        raise ValueError("The design stage isn't installed here: pip install 'bonkbuild[design]'")
    from .design import direction, stage

    db = default_db()
    b = rebuild(RequirementsSpec.model_validate(req["spec"]), list(req["key"]), db)
    if not _one.acquire(blocking=False):
        raise ValueError("Another design is still running. Wait until it is done.")
    try:
        with tempfile.TemporaryDirectory() as t:
            picture, mark = _picture(req.get("image"), Path(t), "picture"), _picture(req.get("mark"), Path(t), "logo")
            model = _model(req) if req.get("llm") else None
            look = direction.read(str(req.get("look", ""))[:2000], picture, mark, llm=model is not None, model=model)
        id = f"{re.sub(r'[^a-z0-9]+', '-', b.name.lower()).strip('-')[:40]}-{datetime.now():%Y%m%d-%H%M%S}"
        job = jobs[id] = Job((OUT / id).resolve(), [*look.because])
    except BaseException:
        _one.release()
        raise

    def work() -> None:
        try:
            done = stage.run(b, db, look, job.folder, say=job.lines.append)
            job.model = done.model
            job.design = done
        except Exception as e:  # noqa: BLE001  the page has to hear about anything that goes wrong in here
            job.error = str(e) or type(e).__name__
        finally:
            _one.release()

    threading.Thread(target=work, daemon=True).start()
    return {"job": id}


def _progress(job: Job) -> dict[str, Any]:
    out: dict[str, Any] = {"lines": job.lines, "done": job.design is not None, "failed": job.error}
    if job.design is None:
        return out
    from .design import qa

    r, d = qa.load(job.folder), job.design
    s = qa.state(r, job.folder)
    b = d.build
    return out | {
        "folder": str(job.folder), "state": s, "means": qa.MEANS[s], "signed_by": r.signed_by if s == "approved" else "", "signed_at": r.signed_at,
        "checks": [c.model_dump() for c in r.checks], "waivers": [w.model_dump() for w in r.waivers],
        "bench": [t.model_dump() | {"result": t.result, "wanted": t.wanted} for t in r.bench], "files": sorted([*r.files, qa.RECORD, qa.REPORT]),
        "made": [m.model_dump() for m in b.made], "solids": [x.model_dump() for x in b.solids], "physics": b.physics, "model": job.model, "steps": as_data(b),
        "colors": {"body": d.direction.body, "accent": d.direction.accent, "board": d.board.mask}, "because": d.direction.because,
    }  # fmt: skip


def file(path: str) -> bytes | None:
    """`<job>.zip` or `<job>/<name>`. Only names in the job's own record are served."""
    id, _, name = path.partition("/")
    job = jobs.get(id.removesuffix(".zip"))
    if job is None or job.design is None:
        return None
    from .design import qa

    names = [*qa.load(job.folder).files, qa.RECORD, qa.REPORT]
    if name:
        return (job.folder / name).read_bytes() if name in names and (job.folder / name).is_file() else None
    if not id.endswith(".zip"):
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            if (job.folder / n).is_file():
                z.write(job.folder / n, f"{job.folder.name}/{n}")
    return buf.getvalue()
