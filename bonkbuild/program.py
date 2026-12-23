"""The program for the controller of something new: a language model writes it, code checks it against the circuit and compiles it.

It is only ever compiled for the controller, never run on this computer. Libraries come from authors on a list, because a library may bring a
script that runs while compiling.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from .things.circuit import BOARDS, pins_h, platformio, signals
from .things.model import Circuit, Program

AUTHORS = {  # whose libraries may be used: makers of parts, and people whose libraries everybody uses
    "adafruit", "sparkfun", "arduino-libraries", "pololu", "seeed-studio", "dfrobot", "stm32duino", "sensirion", "bosch sensortec", "robotis-git", "m5stack",
    "bblanchon", "h2zero", "knolleary", "fastled", "olikraus", "bodmer", "lovyan03", "waspinator", "teemuatlut", "madhephaestus", "roboticsbrno",
    "milesburton", "paulstoffregen", "robtillaart", "mikalhart", "sandeepmistry", "jgromes", "miguelbalboa", "zinggjm", "electroniccats", "br3ttb",
    "links2004", "me-no-dev", "mathertel", "thomasfredericks", "evert-arias", "crankyoldgit", "z3t0", "arduino-irremote", "earlephilhower", "tzapu",
    "bogde", "wollewald", "gin66", "nrf24", "johnrickman", "marcoschwartz", "felias-fogg", "lennarthennigs", "rfetick", "jrowberg", "plerup",
}  # fmt: skip
CALLS = r"(?:pinMode|digitalWrite|digitalRead|analogRead|analogWrite|analogReadMilliVolts|ledcAttachPin|ledcAttach|attachInterrupt|touchRead|tone|pulseIn)"
WAIT = 1500


def wrong(c: Circuit, p: Program) -> list[str]:
    """What can be said without a compiler, in words that help to correct it."""
    out = []
    code = re.sub(r"//.*?$|/\*.*?\*/", " ", p.main, flags=re.S | re.M)
    if not re.search(r'#include\s+"pins\.h"', code):
        out.append('Write `#include "pins.h"`. It has every pin as a constant, such as `pin::SDA`.')
    if raw := re.findall(rf"\b{CALLS}\s*\(\s*(?:\d+|A\d+|D\d+)\b", code):
        out.append(f"`{raw[0]}` has a pin written out. Use the constant from pins.h.")
    names = {n for n, _, _ in signals(c)}
    used = set(re.findall(r"\bpin::(\w+)", code))
    if "using namespace pin" in code:
        used |= {n for n in names if re.search(rf"\b{n}\b", code)}
    if odd := sorted(used - names):
        out.append(f"pins.h has no `pin::{odd[0]}`. It has {', '.join(sorted(names))}.")
    if idle := sorted(names - used):
        out.append(f"The circuit has {', '.join(idle[:8])}, and the program never uses {'them' if len(idle) > 1 else 'it'}.")
    if re.search(r'#\s*include\s*(?:[<"]\s*/|[<"][^>"]*\.\.)|\b(?:__)?asm(?:__)?\b|incbin|#\s*embed', code):
        out.append("Leave out assembler, embedded files, and includes from other folders.")
    if not re.search(r"\bvoid\s+setup\s*\(", code) or not re.search(r"\bvoid\s+loop\s*\(", code):
        out.append("It needs `void setup()` and `void loop()`.")
    if gone := [x for x in p.libs if x.split("/")[0].lower() not in AUTHORS]:
        out.append(f"`{gone[0]}` isn't by an author on our list. Use one of theirs, or do without: {', '.join(sorted(AUTHORS))}.")
    if long := [n for n in re.findall(r"\bdelay\s*\(\s*(\d+)\s*\)", code.partition("loop")[2]) if int(n) > 200]:
        out.append(f"`delay({long[0]})` in the loop leaves it deaf for that long. Use millis().")
    return out


def files(c: Circuit, p: Program) -> dict[str, str]:
    return {"firmware/platformio.ini": platformio(c, p.libs), "firmware/src/pins.h": pins_h(c), "firmware/src/main.cpp": p.main.rstrip() + "\n"}


def compiler() -> str | None:
    return shutil.which("pio") or shutil.which("platformio")


def compiled(c: Circuit, p: Program) -> tuple[bool, str]:
    """(it compiles, how full it is or what the compiler said). RuntimeError when there is no compiler here."""
    pio = compiler()
    if not pio:
        raise RuntimeError("PlatformIO isn't on this computer")
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        for name, text in files(c, p).items():
            f = t / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        try:
            r = subprocess.run([pio, "run", "-d", str(t / "firmware")], capture_output=True, encoding="utf-8", errors="replace", timeout=WAIT)
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"compiling took longer than {WAIT // 60} minutes") from e
        said = (r.stdout + r.stderr).replace(str(t), "")
    if r.returncode == 0:
        full = [f"{m[1]} % of its {k}" for k, name in (("memory", "RAM"), ("flash", "Flash")) if (m := re.search(rf"{name}:.*?([\d.]+)% ", said))]
        return True, f"It takes {' and '.join(full)}." if full else ""
    lines = [x for x in said.splitlines() if re.search(r"error|undefined reference|UnknownPackage|not find", x, re.I)]
    if not any("main.cpp" in x for x in lines) and re.search(r"HTTPClientError|InternetConnection|PackageException|Could not (?:install|connect)", said):
        raise RuntimeError("PlatformIO couldn't download what it needs")
    return False, "\n".join((lines or said.splitlines()[-12:])[:12])[:1800]


def board_name(c: Circuit) -> str:
    return BOARDS[c.board][0] if c.board in BOARDS else "controller"
