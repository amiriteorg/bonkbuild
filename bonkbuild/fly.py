"""Puts a build in the air (or on the floor) in a Bonk simulation and measures what it does.

Uses its own hover controller with the build's real geometry and thrust limits. Bonk's built-in one assumes the
size, spin directions and 2.5 N rotors of Bonk's own demo drone, so it can't fly other machines (docs/GAPS.md).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from math import sqrt
from pathlib import Path

from . import mech
from .db import PartsDB, default_db
from .export import TORQUE_RATIO, _rotors, _wheel, urdf
from .schemas import VerifiedBuild
from .vehicles.multirotor import MOTORS

Vec = tuple[float, float, float]
JOINT_DRAG = 0.1  # N m s, rapier3d MultibodyJoint::default_damping
SERVO_GAIN = 0.5  # N m s, WHEEL_GAIN in Bonk's robot.rs


def _dot(a: Vec, b: Vec) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def _cross(a: Vec, b: Vec) -> Vec:
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


@dataclass
class Hover:
    """Position hold for any four-rotor X. World is z up. Body axes are passed in world coordinates."""

    mass: float
    inertia: Vec
    rotors: list[tuple[Vec, int]]
    max_n: float
    target: Vec
    integral: float = 0.0
    omega: float = 18.0
    peak: float = field(default=0.0)

    @classmethod
    def of(cls, b: VerifiedBuild, target: Vec) -> Hover:
        mass, c, t = mech.inertia(b.solids)
        at, each = _rotors(b, c)
        rot = [(p, spin) for p, (_, _, spin) in zip(at, MOTORS, strict=True)]
        return cls(mass, (t[0][0], t[1][1], t[2][2]), rot, each, target)

    def step(self, p: Vec, v: Vec, bx: Vec, by: Vec, bz: Vec, gyro: Vec, dt: float) -> list[float]:
        """`gyro` is body rates in body axes. Returns newtons per rotor, motor 1 first."""
        e = [t - x for t, x in zip(self.target, p, strict=True)]
        self.integral = max(-1.0, min(1.0, self.integral + e[2] * dt))
        az = max(-5.0, min(8.0, 8 * e[2] - 4 * v[2] + 2 * self.integral))
        thrust = self.mass * (9.80665 + az) / max(bz[2], 0.5)
        ax, ay = (max(-3.0, min(3.0, 4 * e[i] - 4 * v[i])) for i in (0, 1))
        n = sqrt(ax * ax + ay * ay + 9.80665**2)
        err = _cross(bz, (ax / n, ay / n, 9.80665 / n))
        w2, d = self.omega**2, 2 * self.omega
        tx = self.inertia[0] * (w2 * _dot(err, bx) - d * gyro[0])
        ty = self.inertia[1] * (w2 * _dot(err, by) - d * gyro[1])
        tz = self.inertia[2] * -8 * gyro[2]
        sxx = sum(r[0][0] ** 2 for r in self.rotors)
        syy = sum(r[0][1] ** 2 for r in self.rotors)
        out = [
            thrust / 4 + tx * r[1] / syy - ty * r[0] / sxx - spin * tz / (4 * TORQUE_RATIO) for r, spin in self.rotors
        ]
        out = [max(0.0, min(self.max_n, f)) for f in out]
        self.peak = max(self.peak, *out)
        return out


# ------------------------------------------------------------------------------ Bonk


def find_bonk() -> str | None:
    env = os.environ.get("BONK_BIN")
    if env:
        return env
    near = Path(__file__).resolve().parents[2] / "bonk" / "target" / "release" / "bonk"
    return str(near) if near.exists() else shutil.which("bonk")


class Bonk:
    def __init__(self, binary: str, scene: str):
        self.p = subprocess.Popen([binary, "sim", scene], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, encoding="utf-8")
        self.dt = self._read().get("step_dt", 1 / 120)

    def _read(self) -> dict:
        assert self.p.stdout
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("bonk stopped")
        r = json.loads(line)
        if not r.get("ok"):
            raise RuntimeError(r.get("error", "bonk reported an error"))
        return r

    def call(self, op: str, **kw) -> dict:
        assert self.p.stdin
        self.p.stdin.write(json.dumps({"op": op, **kw}) + "\n")
        self.p.stdin.flush()
        return self._read()

    def close(self) -> None:
        self.p.kill()
        self.p.wait()
        for f in (self.p.stdin, self.p.stdout):
            if f:
                f.close()


def _zup(v: list[float]) -> Vec:
    """Bonk's world is y up."""
    return (v[0], -v[2], v[1])


def _axes(q: list[float]) -> tuple[Vec, Vec, Vec]:
    x, y, z, w = q
    return (
        _zup([1 - 2 * (y * y + z * z), 2 * (x * y + z * w), 2 * (x * z - y * w)]),
        _zup([2 * (x * y - z * w), 1 - 2 * (x * x + z * z), 2 * (y * z + x * w)]),
        _zup([2 * (x * z + y * w), 2 * (y * z - x * w), 1 - 2 * (x * x + y * y)]),
    )


def run(b: VerifiedBuild, db: PartsDB | None = None, *, scene: str = "room", seconds: float = 6, at=(0.2, 0.75)) -> dict:
    """Hover half a metre up, or drive straight ahead, and report what happened."""
    binary = find_bonk()
    if not binary:
        raise FileNotFoundError("Bonk isn't installed here. Build it from github.com/amiriteorg/bonk or set BONK_BIN.")
    if b.vehicle_type not in ("multirotor", "rover"):
        raise ValueError("Bonk can fly quadcopters and drive rovers. It has no wings, and an arm has nowhere to go.")
    sim = Bonk(binary, scene)
    try:
        model = _undo_joint_drag(urdf(b, db or default_db()))
        r = sim.call("add_robot", kind="urdf", at=list(at), yaw=0.0, urdf=model)["robot"]
        obs = sim.call("step", n=30, actions={})["obs"][r]
        n = int(seconds / sim.dt)
        return _hover(sim, r, obs, b, n) if b.vehicle_type == "multirotor" else _drive(sim, r, obs, b, n)
    finally:
        sim.close()


def _undo_joint_drag(xml: str) -> str:
    """Bonk's physics engine drags on every joint with 0.1 N m per rad/s, which swamps palm-size gearmotors.
    Give each motor that much more so its net torque at top speed is the real one. Only for this run."""

    def fix(m: re.Match[str]) -> str:
        return f'effort="{float(m[1]) + JOINT_DRAG * float(m[2]):.4g}" velocity="{m[2]}"'

    return re.sub(r'effort="([^"]*)" velocity="([^"]*)"', fix, xml)


def _hover(sim: Bonk, r: int, obs: dict, b: VerifiedBuild, n: int) -> dict:
    x, y, z = _zup(obs["base"]["position"])
    h = Hover.of(b, (x, y, z + 0.5))
    err: list[float] = []
    for i in range(n):
        base = obs["base"]
        p, v = _zup(base["position"]), _zup(base["linear_velocity"])
        f = h.step(p, v, *_axes(base["orientation"]), tuple(obs["imu"]["imu"]["gyro"]), sim.dt)  # type: ignore[arg-type]
        obs = sim.call("step", n=1, actions={str(r): {"rotors": f}})["obs"][r]
        if i > n * 2 // 3:
            err.append(sqrt(sum((a - t) ** 2 for a, t in zip(p, h.target, strict=True))))
    ok = max(err) < 0.05
    return {"ok": ok, "worst_error_mm": round(max(err) * 1000, 1), "hover_n_per_rotor": round(h.mass * 9.80665 / 4, 3),
            "max_n_per_rotor": round(h.max_n, 3), "peak_n": round(h.peak, 3)}  # fmt: skip


def _drive(sim: Bonk, r: int, obs: dict, b: VerifiedBuild, n: int) -> dict:
    speed = min(0.2, (b.physics["speed_mps"] or 0.2) * 0.5)
    w = speed / _wheel(b)[0] * (1 + JOINT_DRAG / SERVO_GAIN)  # the same drag makes its speed servo settle low
    act = {str(r): {"joints": {j: {"velocity": w} for j in obs["joints"]}}}
    a = _zup(obs["base"]["position"])
    obs = sim.call("step", n=n, actions=act)["obs"][r]
    c = _zup(obs["base"]["position"])
    went = sqrt((c[0] - a[0]) ** 2 + (c[1] - a[1]) ** 2)
    want = speed * n * sim.dt
    return {"ok": 0.9 * want < went < 1.1 * want, "distance_m": round(went, 3), "expected_m": round(want, 3)}
