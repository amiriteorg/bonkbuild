"""Firmware for the rover, made for this exact machine, compiled for its controller and driven in simulation.

The drones fly ArduPilot, so nothing is written for them: their settings file is flown in sitl.py instead.
"""

from __future__ import annotations

import ctypes
import re
import shutil
import subprocess
import tempfile
from math import atan2, hypot, pi
from pathlib import Path

from ..db import PartsDB
from ..export import _motor_nm, _wheel, mjcf, pins_h
from ..schemas import VerifiedBuild

SOURCE = Path(__file__).parent / "rover_firmware"
STEP_S = 0.01


def supported(b: VerifiedBuild) -> bool:
    parts = {x.part_id for x in b.bom}
    pins = b.electrical_audit.get("pins") or {}
    return b.vehicle_type == "rover" and "raspberry_pi_pico_2w" in parts and {"ENC_LA", "MOTOR_PWMA", "LIDAR_TX"} <= pins.keys()


def numbers(b: VerifiedBuild, db: PartsDB) -> dict[str, float]:
    ch = db[next(x.part_id for x in b.bom if x.category == "chassis")]
    enc, mo = db[next(x.part_id for x in b.bom if x.category == "encoder")], db[ch.s.motors]
    ratio = float(re.match(r"([\d.]+):1", mo.name)[1])  # type: ignore[index]
    per_motor_turn = float(re.search(r"([\d.]+) CPR", enc.name)[1])  # type: ignore[index]
    volts = ch.s.battery_cells * 1.15
    full = mo.s.rpm * volts / mo.s.test_v * 2 * pi / 60
    r, track = _wheel(b)
    top = (b.physics["speed_mps"] or 0.3) * 0.7  # leaves the control something to work with on a tired pack
    return {"counts_per_turn": ratio * per_motor_turn, "wheel_radius_m": r, "track_m": track, "full_speed": round(full, 3), "max_mps": round(top, 2),
            "max_turn": round(2 * top / track, 2)}  # fmt: skip


def config_h(b: VerifiedBuild, db: PartsDB) -> str:
    n = numbers(b, db)
    baud = next(x.baud for part in b.bom for x in db[part.part_id].links if part.category == "lidar" and x.baud)
    pins = pins_h(b).split("#define WHEEL_RADIUS_M")[0].rstrip()
    rows = "".join(f"  {v:g}{'.0' if float(v).is_integer() else ''}f,  // {k}\n" for k, v in n.items())
    return (
        f'{pins}\n\n#include "core.h"\n\n#define LIDAR_BAUD {baud}\n\n'
        f"static const Config ROVER = {{\n{rows}}};\n"
    )


def files(b: VerifiedBuild, db: PartsDB) -> dict[str, str]:
    out = {str(p.relative_to(SOURCE)): p.read_text(encoding="utf-8") for p in sorted(SOURCE.rglob("*")) if p.is_file()}
    return out | {"src/config.h": config_h(b, db)}


def find() -> str | None:
    return shutil.which("pio") or shutil.which("platformio")


def compile_it(folder: Path, pio: str) -> dict:
    """Build for the real controller, in a copy, with the example network name. {"ok", "tool", "said", "flash_pct", "ram_pct", "uf2"}"""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp) / "fw"
        shutil.copytree(folder, t, ignore=shutil.ignore_patterns(".pio", "local.h"))
        shutil.copy(t / "src/local.example.h", t / "src/local.h")
        r = subprocess.run([pio, "run", "-d", str(t)], capture_output=True, text=True, timeout=1800, encoding="utf-8")
        text = r.stdout + r.stderr
        ours = [x for x in text.splitlines() if re.search(r"src/(main|core)\.cpp.*warning:|config\.h.*warning:", x)]
        use = {k: float(m[1]) for k in ("RAM", "Flash") if (m := re.search(rf"{k}:.*?([\d.]+)% ", text))}
        ok = r.returncode == 0 and (t / ".pio/build/pico2w/firmware.uf2").exists()
        v = subprocess.run([pio, "--version"], capture_output=True, text=True, encoding="utf-8").stdout.strip()
        return {"ok": ok and not ours, "tool": v, "said": "\n".join(ours) if ok else text[-1500:], "flash_pct": use.get("Flash"), "ram_pct": use.get("RAM")}


# --------------------------------------------------------------- the same control code, in a simulator


_GLUE = """
#include "core.h"
extern "C" {
Drive* make(float a, float b, float c, float d, float e, float f) { return new Drive(Config{a, b, c, d, e, f}); }
void drop(Drive* d) { delete d; }
int say(Drive* d, const char* line, unsigned now) { return obey(*d, line, now); }
void step(Drive* d, int l, int r, unsigned now, float* out) {
  const State& s = d->step(l, r, now);
  float v[] = {s.left, s.right, s.x, s.y, s.heading, s.v, s.w, (float)s.fault, (float)s.stopped};
  for (int i = 0; i < 9; i++) out[i] = v[i];
}
int quad(int a, int b) { return quadrature(a, b); }
}
"""
FIELDS = ("left", "right", "x", "y", "heading", "v", "w", "fault", "stopped")


class Core:
    """core.cpp, compiled for this computer."""

    def __init__(self, n: dict[str, float]) -> None:
        cxx = shutil.which("c++") or shutil.which("g++") or shutil.which("clang++")
        if not cxx:
            raise FileNotFoundError("no C++ compiler on this computer")
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        (t / "glue.cpp").write_text(_GLUE, encoding="utf-8")
        subprocess.run([cxx, "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", f"-I{SOURCE / 'src'}", str(SOURCE / "src/core.cpp"),
                        str(t / "glue.cpp"), "-o", str(t / "core.so")], check=True, capture_output=True)  # fmt: skip
        self.lib = ctypes.CDLL(str(t / "core.so"))
        self.lib.make.restype = ctypes.c_void_p
        self.lib.make.argtypes = [ctypes.c_float] * 6
        self.lib.say.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint]
        self.lib.step.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.POINTER(ctypes.c_float)]
        self.p = self.lib.make(*n.values())
        self.out = (ctypes.c_float * 9)()

    def say(self, line: str, now: int) -> bool:
        return bool(self.lib.say(self.p, line.encode(), now))

    def step(self, left: int, right: int, now: int) -> dict[str, float]:
        self.lib.step(self.p, left, right, now, self.out)
        return dict(zip(FIELDS, self.out, strict=True))


class Bench:
    """The rover in MuJoCo with real motor curves, its encoders and motors joined to the compiled control code."""

    def __init__(self, b: VerifiedBuild, db: PartsDB, *, battery: float = 1.0, flip_right: bool = False) -> None:
        import mujoco

        self.mj, self.n = mujoco, numbers(b, db)
        stall = _motor_nm(b, db)
        xml = re.sub(r'<velocity name="(\w+)" joint="(\w+)" [^>]*/>', r'<motor name="\1" joint="\2"/>', mjcf(b, db))
        self.m = mujoco.MjModel.from_xml_string(xml)
        self.d = mujoco.MjData(self.m)
        mujoco.mj_forward(self.m, self.d)
        self.core, self.ms = Core(self.n), 0
        self.stall, self.full, self.flip = stall * battery, self.n["full_speed"] * battery, -1 if flip_right else 1
        self.held = False
        self.s = self.core.step(0, 0, 0)

    def pose(self) -> tuple[float, float, float]:
        q = self.d.qpos

        return float(q[0]), float(q[1]), atan2(2 * (q[3] * q[6] + q[4] * q[5]), 1 - 2 * (q[5] ** 2 + q[6] ** 2))

    def run(self, seconds: float, line: str | None = None, *, keep_talking: bool = True) -> dict[str, float]:
        # A brushed motor's torque falls with speed. As joint damping the simulator solves that part exactly.
        self.m.dof_damping[6:8] = 50 if self.held else self.stall / self.full  # held: a hand on both wheels
        for i in range(round(seconds / STEP_S)):
            if line and (i == 0 or keep_talking and i % 10 == 0):
                assert self.core.say(line, self.ms)
            drive = (self.s["left"], self.s["right"] * self.flip)
            for _ in range(round(STEP_S / self.m.opt.timestep)):
                for k in (0, 1):
                    self.d.ctrl[k] = self.stall * drive[k]
                self.mj.mj_step(self.m, self.d)
            self.ms += 10
            counts = [int(self.d.qpos[7 + k] / (2 * pi) * self.n["counts_per_turn"]) for k in (0, 1)]
            self.s = self.core.step(*counts, self.ms)
        return self.s


def drive(b: VerifiedBuild, db: PartsDB) -> list[tuple[str, bool, str]]:
    """Five things that must be true before this code meets a floor. Returns (name, passed, numbers)."""
    out = []
    t = Bench(b, db)
    v = min(0.2, t.n["max_mps"])
    t.run(1.0, f"V {v} 0")
    x0, y0, a0 = t.pose()
    t.run(4.0, f"V {v} 0")
    x, y, a = t.pose()
    got = hypot(x - x0, y - y0) / 4
    out.append(("Holds its speed", abs(got - v) < 0.05 * v, f"Asked for {v:.2f} m/s, drove {got:.3f} m/s on a 6.9 V pack."))

    t = Bench(b, db, battery=0.87)  # 1.0 V a cell: empty
    side = 0.5
    for _ in range(4):
        t.run(side / v, f"V {v} 0")
        t.run(pi / 2 / 1.0, "V 0 1.0")
    s = t.run(1.0, "S")
    x, y, a = t.pose()
    miss = hypot(s["x"] - x, s["y"] - y)
    out.append(("Knows where it is", miss < 0.05, f"After a {side:g} m square on an empty pack, its own position is {miss * 1000:.0f} mm off the real one."))

    t = Bench(b, db)
    t.run(1.5, f"V {v} 0")
    s = t.run(1.2, f"V {v} 0", keep_talking=False)
    x0, y0, _ = t.pose()
    t.run(0.5)
    x, y, _ = t.pose()
    out.append(("Stops when the radio goes quiet", hypot(x - x0, y - y0) < 0.003 and s["stopped"] == 1, "Standing still 1.2 s after the last command."))

    t = Bench(b, db)
    t.held = True
    s = t.run(1.5, f"V {t.n['max_mps']} 0")
    out.append(("Lets go when it's stuck", s["fault"] == 1 and s["left"] == s["right"] == 0, "Both wheels held: motors off within 1.5 s."))

    t = Bench(b, db, flip_right=True)
    s = t.run(1.5, f"V {v} 0")
    x, y, a = t.pose()
    ok = s["fault"] == 2 and s["right"] == 0
    out.append(("Notices a motor wired backwards", ok, f"Motors off after {hypot(x, y) * 100:.0f} cm and {abs(a) * 57.3:.0f} degrees of turning."))
    return out


