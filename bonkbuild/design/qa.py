"""The quality record: which tool passed what, what still has to be measured on a bench, and who signed.

A design moves up only on evidence, one state at a time:

    failed           a check failed
    designed         drawn, but at least one machine check has not been run
    machine-checked  every machine check ran and passed
    bench-tested     and every bench test was done on the real thing, inside its limits
    approved         and a named person signed

Every file is fingerprinted. Change one and the record says "changed" until the design is checked again. This catches slips.
It is not a cryptographic signature: someone who edits the record on purpose can.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import Field

from ..schemas import Strict, VerifiedBuild

RECORD, REPORT = "qa.json", "QA.md"
IGNORED = {RECORD, REPORT, ".DS_Store", "local.h", "fp-info-cache"}


class MachineCheck(Strict):
    id: str
    group: Literal["Machine", "Circuit board", "Printed parts", "Guard frame", "Software"]
    label: str
    tool: str
    result: Literal["pass", "fail", "not run"]
    detail: str


class BenchTest(Strict):
    id: str
    label: str
    how: str
    unit: str = Field("", description="empty for a yes or no")
    low: float | None = None
    high: float | None = None
    value: float | bool | None = None
    by: str = ""
    at: str = ""

    @property
    def result(self) -> str:
        if self.value is None:
            return "to do"
        if not self.unit:
            return "pass" if self.value is True else "fail"
        v = float(self.value)
        return "pass" if (self.low is None or v >= self.low) and (self.high is None or v <= self.high) else "fail"

    @property
    def wanted(self) -> str:
        if not self.unit:
            return "yes"
        if self.low is not None and self.high is not None:
            return f"{self.low:g} to {self.high:g} {self.unit}"
        return f"at least {self.low:g} {self.unit}" if self.low is not None else f"at most {self.high:g} {self.unit}"


class Waiver(Strict):
    check: str
    by: str
    why: str
    at: str


class Record(Strict):
    machine: str
    key: list[str]
    made: str
    files: dict[str, str]
    checks: list[MachineCheck]
    bench: list[BenchTest]
    waivers: list[Waiver] = []
    signed_by: str = ""
    signed_at: str = ""
    signed_digest: str = ""

    def digest(self) -> str:
        """What a signature covers: files, results and waivers."""
        text = self.model_dump_json(exclude={"signed_by", "signed_at", "signed_digest"})
        return hashlib.sha256(text.encode()).hexdigest()


def fingerprints(folder: Path) -> dict[str, str]:
    return {
        str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(folder.rglob("*"))
        if p.is_file() and p.name not in IGNORED and p.suffix != ".kicad_prl" and ".pio" not in p.parts
    }


def changed(r: Record, folder: Path) -> list[str]:
    now = fingerprints(folder)
    return sorted(k for k in r.files.keys() | now.keys() if r.files.get(k) != now.get(k))


def state(r: Record, folder: Path | None = None) -> str:
    waived = {w.check for w in r.waivers}
    if folder and changed(r, folder):
        return "changed"
    if any(c.result == "fail" for c in r.checks) or any(t.result == "fail" for t in r.bench):
        return "failed"
    if any(c.result == "not run" and c.id not in waived for c in r.checks):
        return "designed"
    if any(t.result != "pass" for t in r.bench):
        return "machine-checked"
    return "approved" if r.signed_by and r.signed_digest == r.digest() else "bench-tested"


MEANS = {
    "changed": "A file is different from the one that was checked. Run the design again, or put the file back.",
    "failed": "Something failed. Don't build or fly it as it is.",
    "designed": "Drawn, but not every check could run on this computer. Don't order anything yet.",
    "machine-checked": "Every check a computer can do has passed. Build one, then do the bench tests. Nothing here has met the real world yet.",
    "bench-tested": "Every bench test passed. It waits for a person to sign.",
    "approved": "Checked, tested on the bench and signed.",
}


# ------------------------------------------------------------------------------- changes


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")


def load(folder: Path) -> Record:
    f = folder / RECORD
    if not f.exists():
        raise FileNotFoundError(f"no {RECORD} in {folder}. Make one with: bonkbuild design")
    return Record.model_validate_json(f.read_text(encoding="utf-8"))


def save(r: Record, folder: Path) -> None:
    (folder / RECORD).write_text(r.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (folder / REPORT).write_text(markdown(r, folder), encoding="utf-8")


def _who(name: str) -> str:
    if not name.strip():
        raise ValueError("say who: --by NAME")
    return name.strip()


def measure(folder: Path, test: str, value: str, by: str) -> BenchTest:
    r = load(folder)
    t = next((t for t in r.bench if t.id == test), None)
    if t is None:
        raise ValueError(f"no bench test called {test}. There are: {', '.join(x.id for x in r.bench)}")
    if t.unit:
        t.value = float(value)
    elif value.lower() in ("yes", "no"):
        t.value = value.lower() == "yes"
    else:
        raise ValueError(f"{test} is a yes or no")
    t.by, t.at = _who(by), _now()
    save(r, folder)
    return t


def waive(folder: Path, check: str, by: str, why: str) -> None:
    """For a check that could not run. A failed check can't be waived: fix the design."""
    r = load(folder)
    c = next((c for c in r.checks if c.id == check), None)
    if c is None or c.result != "not run":
        raise ValueError(f"{check} is not a check that was left out" if c is None else f"{check}: {c.result}. Only a check that did not run can be waived.")
    if len(why.strip()) < 10:
        raise ValueError("say why in a sentence: --why TEXT")
    r.waivers = [w for w in r.waivers if w.check != check] + [Waiver(check=check, by=_who(by), why=why.strip(), at=_now())]
    save(r, folder)


def sign(folder: Path, by: str) -> None:
    r = load(folder)
    s = state(r, folder)
    if s not in ("bench-tested", "approved"):
        raise ValueError(f"can't sign: the design is {s}. {MEANS[s]}")
    r.signed_by, r.signed_at = _who(by), _now()
    r.signed_digest = r.digest()
    save(r, folder)


# --------------------------------------------------------------------------- bench tests


def _t(id: str, label: str, how: str, unit: str = "", low: float | None = None, high: float | None = None) -> BenchTest:
    # three figures: nobody reads 113.94 g off a kitchen scale
    three = [None if v is None else float(f"{v:.3g}") for v in (low, high)]
    return BenchTest(id=id, label=label, how=how, unit=unit, low=three[0], high=three[1])


def bench_plan(b: VerifiedBuild) -> list[BenchTest]:
    """In the order to do them: nothing powered, then power without modules, then modules, then movement."""
    p = b.physics
    weigh = _t("weight", "Weight, ready to go", f"On a scale, with the battery in. Worked out: {p['auw_g']:.0f} g.", "g", p["auw_g"] * 0.9, p["auw_g"] * 1.1)
    short = _t("short", "No short on the bare board", "Meter on ohms, 5V to GND, nothing plugged in.", "ohm", 1000)
    runtime = _t("runtime", "Running time", f"From full until the low-battery warning. Worked out: {p['time_min']:.0f} min.", "min",
                 max(p["time_min"] * 0.75, b.spec.constraints.min_flight_time_min or 0))  # fmt: skip
    if b.vehicle_type == "rover":
        return [
            short,
            _t("polarity", "Battery the right way round", "Power switch off, no modules in. Meter on volts at the battery terminal.", "V", 6.0, 9.0),
            _t("rail_5v", "5 V rail", "Only the regulator in its socket. TP1 to TP3.", "V", 4.85, 5.2),
            _t("rail_3v3", "3.3 V rail", "Controller in its socket too. TP2 to TP3.", "V", 3.2, 3.4),
            _t("lidar_plug", "Lidar plug", "Before plugging in: red wire at the contact marked VCC, black at GND. The plug's shape doesn't prove it."),
            _t("bracket", "Bracket fits", "Its screws don't touch a cell, the cover closes, and nothing blocks the lidar's view."),
            _t("left_wheel", "Left wheel", "Wheels off the ground. Send `T L`: the left wheel turns forward and its count goes up. "
               "If not, change local.h as it says there."),
            _t("right_wheel", "Right wheel", "Send `T R`: the right wheel turns forward and its count goes up."),
            _t("metre", "One metre", "Drive until its own x says 1.00. Measure with a tape.", "m", 0.95, 1.05),
            _t("turn", "One full turn", "Turn until its own heading comes back to 0. Measure how far off it is.", "degrees", 0, 10),
            _t("silence", "Stops without a command", "Stop sending while it drives. Seconds until it stands still.", "s", 0, 1.0),
            _t("stuck", "Lets go when stuck", "Hold it against a wall. The motors cut out within two seconds and stay off until you send `S`."),
            _t("current", "Current while driving", f"Meter in the switch line, flat floor. Worked out: {p['drive_a']:.2f} A.", "A",
               p["drive_a"] * 0.5, p["drive_a"] * 1.5),
            weigh, runtime,
        ]  # fmt: skip
    hover, own = p["hover_a"], next((m for m in b.made if m.listed), None)
    frame = [
        _t("frame_weight", "Frame weight", f"The bare print on a scale. The drawing weighs {own.mass_g:.1f} g.", "g", own.mass_g * 0.9, own.mass_g * 1.1),
        _t("frame_press", "Frame holds", "Stand it on its side on a kitchen scale and press until it shows 1000 g, once for each hoop. "
           "No crack, no white line, and the layers stay together."),
        _t("frame_motors", "Motors sit right", "Motors screwed on. Every one spins freely by hand. "
           "Meter on beep, one motor wire to its screws: silence, or a screw is too long."),
    ] if own else []  # fmt: skip
    return [
        *frame,
        short,
        _t("cable_1", "Radio cable is straight", "Meter on beep. Every contact goes to the same contact at the other end, 5V to 5V and GND to GND."),
        _t("cable_2", "Compass cable is straight", "The same for the other cable."),
        _t("rail_5v", "5 V rail", "Props off. Power through a current limiter. 5V to GND on the receiver pads.", "V", 4.8, 5.25),
        _t("rail_3v3", "3.3 V rail", "VIN to GND on the compass board.", "V", 3.2, 3.4),
        *[_t("canopy", "Canopy holds", "Both clips click under the board. It stays on when you shake it upside down, and no cable reaches a prop.")
          for m in b.made if m.id == "canopy"],
        weigh,
        _t("balance", "Balance", "Lift it at two opposite fingertips under the middle of the frame. How far off is the balance point?", "mm", 0, 4),
        _t("motor_order", "Motor order and direction", "Props off. Motor test in the ground station: A, B, C, D run clockwise from the front right "
           "and turn as in wiring.svg."),
        _t("range", "Range sensor", "Hold it 1.00 m above the floor.", "m", 0.95, 1.05),
        _t("compass", "Compass and motor current", "Run the ground station's compass/motor calibration. It reports the interference.", "%", 0, 30),
        _t("failsafe", "Lost radio", "Props off, armed. Switch the transmitter off: it goes to its failsafe within two seconds."),
        _t("kill", "Emergency stop", "Props off, armed. The switch stops all motors at once."),
        _t("hover_current", "Hover current", f"Props on, outdoors or in a net. Worked out: {hover:.2f} A.", "A", hover * 0.75, hover * 1.25),
        _t("hold", "Holds its place", "Half a minute hands off, over a floor with some pattern. How far does it wander?", "m", 0, 0.5),
        _t("warm", "Radio temperature", "Right after landing from five minutes in the air.", "°C", None, 70),
        runtime,
    ]  # fmt: skip


# ------------------------------------------------------------------------------- the page


def markdown(r: Record, folder: Path | None = None) -> str:
    s = state(r, folder)
    out = [f"# Quality record: {r.machine}", "", f"**{s[0].upper() + s[1:]}.** {MEANS[s]}", ""]
    if r.signed_by and s == "approved":
        out += [f"Signed by {r.signed_by}, {r.signed_at}.", ""]
    if folder and (diff := changed(r, folder)):
        out += ["Different from what was checked: " + ", ".join(diff[:12]) + ("…" if len(diff) > 12 else "") + ".", ""]
    waived = {w.check: w for w in r.waivers}
    out += ["## Checked by computer", ""]
    for g in dict.fromkeys(c.group for c in r.checks):
        out += [f"### {g}", "", "| Check | Result | What came out | Tool |", "|---|---|---|---|"]
        for c in r.checks:
            if c.group == g:
                w = waived.get(c.id)
                note = f" Waived by {w.by}: {w.why}" if w else ""
                out.append(f"| {_cell(c.label)} | {c.result} | {_cell(c.detail + note)} | {_cell(c.tool)} |")
        out.append("")
    out += ["## On the bench", "", "Do them in this order and stop at the first one that fails.", ""]
    out += ["| | Test | How | Wanted | Measured |", "|---|---|---|---|---|"]
    for i, t in enumerate(r.bench):
        got = "" if t.value is None else (("yes" if t.value else "no") if not t.unit else f"{t.value:g} {t.unit}") + f", {t.result} ({t.by}, {t.at})"
        out.append(f"| {i + 1} | {_cell(t.label)} `{t.id}` | {_cell(t.how)} | {t.wanted} | {_cell(got)} |")
    out += ["", "Write a result down with `bonkbuild qa measure FOLDER TEST VALUE --by NAME`. When all pass: `bonkbuild qa sign FOLDER --by NAME`.", "",
            f"Made {r.made}. The record covers {len(r.files)} files by their SHA-256."]  # fmt: skip
    return "\n".join(out) + "\n"


def _cell(s: str) -> str:
    return s.replace("|", "\\|").replace("\n", " ")


def new(b: VerifiedBuild, checks: list[MachineCheck], folder: Path) -> Record:
    r = Record(machine=b.name, key=b.key, made=_now(), files=fingerprints(folder), checks=checks, bench=bench_plan(b))
    save(r, folder)
    return r


