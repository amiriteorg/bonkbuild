"""What a long job is doing right now, so whoever waits for it can see that and can stop it.

A job belongs to the context it was started in, so the code deep inside only calls `say()`. Without a job nothing happens.
"""

from __future__ import annotations

import subprocess
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field


class Stopped(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Stopped.")


@dataclass
class Job:
    text: str = ""
    since: float = field(default_factory=time.monotonic)
    stopped: bool = False
    programs: list[subprocess.Popen[str]] = field(default_factory=list)  # the model's own ones, while they are answering
    tell: Callable[[str], None] | None = None  # who wants to hear every step, as the command line does


_jobs: dict[str, Job] = {}
_now: ContextVar[Job | None] = ContextVar("job", default=None)


@contextmanager
def job(id: str, tell: Callable[[str], None] | None = None) -> Iterator[None]:
    """Everything inside belongs to the job `id`. An empty id is no job."""
    if not id:
        yield
        return
    mine = _jobs[id] = Job(tell=tell)
    token = _now.set(mine)
    try:
        yield
    finally:
        _now.reset(token)
        _jobs.pop(id, None)


def say(text: str) -> None:
    if j := _now.get():
        if j.stopped:
            raise Stopped
        if j.tell and text != j.text:
            j.tell(text)
        j.text = text


@contextmanager
def running(p: subprocess.Popen[str]) -> Iterator[None]:
    """`p` answers for the current job: stopping the job ends it too."""
    j = _now.get()
    if j:
        j.programs.append(p)
        if j.stopped:
            p.terminate()
    try:
        yield
    finally:
        if j:
            j.programs.remove(p)
    if j and j.stopped:
        raise Stopped


def look(id: str) -> dict[str, str | int]:
    """For the page: what it is doing and for how many seconds already. Empty text when there is no such job."""
    j = _jobs.get(id)
    return {"text": j.text, "seconds": int(time.monotonic() - j.since)} if j else {"text": "", "seconds": 0}


def stop(id: str) -> None:
    if j := _jobs.get(id):
        j.stopped = True
        for p in [*j.programs]:
            p.terminate()
