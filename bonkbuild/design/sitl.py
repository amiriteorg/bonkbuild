"""Flies the finished drone in ArduPilot's own simulator, with the settings file we would load on the real board.

The physics gets the machine as built: mass, inertia, motor positions by solder pad, hover power, battery. The firmware gets
only ardupilot.param. If the two disagree, for example about motor order, it crashes here instead of in your room.

Needs ArduPilot's simulator for the version we write settings for:
    git clone --recurse-submodules -b Copter-4.7.3 https://github.com/ArduPilot/ardupilot
    cd ardupilot && ./waf configure --board sitl && ./waf copter
    export BONKBUILD_ARDUCOPTER=$PWD/build/sitl/bin/arducopter
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from math import hypot
from pathlib import Path

from .. import mech
from ..db import PartsDB, default_db
from ..export import TORQUE_RATIO, ardupilot_param
from ..schemas import VerifiedBuild

VERSION = "4.7.3"
HEIGHT_M = 1.0
HOLD_S = 30
MAX_DRIFT_M = 0.5
MAX_SHAKE_DPS = 5  # in still air. Tuned well it is under 1; a loop that rings shows 20 or more
# Only the sensor drivers change: the simulator has no MAVLink flow sensor to plug in. Everything else flies as written.
SIM_ONLY = {"FLOW_TYPE": 10, "RNGFND1_TYPE": 100, "SIM_FLOW_ENABLE": 1, "SIM_GPS1_ENABLE": 0, "SIM_WIND_SPD": 0,
            "SIM_SPEEDUP": 4,
            # Stand-ins for the calibrations a person does on the bench.
            **{f"INS_ACC{n}{k}_{a}": v for n in ("", "2") for k, v in (("OFFS", 0.001), ("SCAL", 1.001)) for a in "XYZ"},
            **{f"COMPASS_OFS{n}_{a}": v for n in ("", "2", "3") for a, v in (("X", 5), ("Y", 13), ("Z", -18))},
            "RC1_OPTION": 0, "FS_THR_ENABLE": 0}  # fmt: skip


def find() -> Path | None:
    for c in (os.environ.get("BONKBUILD_ARDUCOPTER"), shutil.which("arducopter")):
        if c and Path(c).is_file():
            return Path(c)
    return None


def frame(b: VerifiedBuild, db: PartsDB) -> dict:
    """The machine as ArduPilot's physics model wants it."""
    p = b.physics
    parts = {x.category: db[x.part_id] for x in b.bom if not x.shared}
    batt, fr, pr = parts["battery"].s, parts["frame"].s, parts["prop"].s
    mass, _, i = mech.inertia(b.solids)
    v_full = batt.cells * (4.35 if batt.chemistry == "LiHV" else 4.2)
    return {
        "mass": round(mass, 4), "diagonal_size": fr.wheelbase_mm / 1000, "moment_inertia": [i[0][0], i[1][1], i[2][2]],
        # refCurrent is the current at 45 degrees in a real wind test. Nobody has flown this, so hover current stands in.
        "refSpd": 10.0, "refAngle": 45.0, "refVoltage": round(p["hover_w"] / p["hover_a"], 2), "refCurrent": p["hover_a"],
        "refAlt": 0, "refTempC": 20, "refBatRes": 0.01 * batt.cells, "maxVoltage": v_full, "battCapacityAh": batt.capacity_mah / 1000,
        "propExpo": 0.5, "refRotRate": 500, "hoverThrOut": round(1 / p["twr"], 3), "pwmMin": 1000, "pwmMax": 2000,
        "spin_min": 0.1, "spin_max": 0.95, "slew_max": 25, "disc_area": 4 * 3.14159 * (pr.diameter_mm / 2000) ** 2,
        "mdrag_coef": 0.1, "num_motors": 4,
        # The simulator's own yaw torque is a guess from the frame size. Use the figure the rest of Bonkbuild uses.
        **{f"motor{n}_yaw": round(spin * TORQUE_RATIO / (0.05 * fr.wheelbase_mm / 1000) / p["hover_throttle"], 2) for n, spin in _spins(b)},
    }  # fmt: skip


def _spins(b: VerifiedBuild) -> list[tuple[int, int]]:
    return sorted((int(n.net[1:]), 1 if "counter" in n.note else -1) for n in b.nets if n.kind == "motor")


def physical_layout(b: VerifiedBuild) -> str:
    """ArduPilot's name for where the motors really are, read from the wiring list, not from the settings."""
    where = {n.net: n.note.split(",")[0] for n in b.nets if n.kind == "motor"}
    order = tuple(where[f"M{i}"] for i in range(1, 5))
    known = {("front right", "rear left", "front left", "rear right"): "x", ("rear right", "front right", "rear left", "front left"): "bfx"}
    return known[order]


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def fly(b: VerifiedBuild, db: PartsDB | None = None, *, binary: Path | None = None, params: str | None = None,
        layout: str | None = None, log: Path | None = None) -> dict:  # fmt: skip
    """Take off, hold for half a minute on optical flow, land. Returns what the simulator measured."""
    from pymavlink import mavutil

    db, binary = db or default_db(), binary or find()
    if not binary:
        raise RuntimeError("ArduPilot's simulator wasn't found. See bonkbuild/design/sitl.py for the three commands that build it.")
    text = params if params is not None else ardupilot_param(b, db)
    layout = layout or physical_layout(b)
    with tempfile.TemporaryDirectory(prefix="bonkbuild_sitl_") as tmp:
        t = Path(tmp)
        (t / "frame.json").write_text(json.dumps(frame(b, db)), encoding="utf-8")
        (t / "ours.param").write_text(text, encoding="utf-8")
        (t / "sim.param").write_text("".join(f"{k},{v}\n" for k, v in SIM_ONLY.items()), encoding="utf-8")
        port = _port()
        # The simulator only reads its frame file relative to the folder it runs in.
        cmd = [str(binary), "--model", f"{layout}:frame.json", "--home", "55.6761,12.5683,10,0", "--speedup", "4", "-w",
               "--defaults", f"{t / 'ours.param'},{t / 'sim.param'}", "--serial0", f"tcp:{port}", "--sim-address", "127.0.0.1"]  # fmt: skip
        out = open(log or t / "sitl.log", "wb")
        proc = subprocess.Popen(cmd, cwd=t, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
        try:
            m = _connect(mavutil, port, proc)
            return _mission(m, mavutil, text, holds="FLOW_TYPE" in text)
        finally:
            proc.kill()
            proc.wait()
            out.close()


def _connect(mavutil, port: int, proc):
    end = time.time() + 30
    while time.time() < end:
        if proc.poll() is not None:
            raise RuntimeError(f"ArduPilot stopped with code {proc.returncode}")
        try:
            m = mavutil.mavlink_connection(f"tcp:127.0.0.1:{port}", source_system=255, retries=1)
            if m.wait_heartbeat(timeout=10):
                return m
        except OSError:
            time.sleep(0.3)
    raise RuntimeError("ArduPilot's simulator didn't answer")


def _mission(m, mavutil, text: str, holds: bool) -> dict:
    mav = mavutil.mavlink
    seen: dict = {}
    notes: list[str] = []
    clock = {"t": 0.0}

    def pump(seconds: float, each=None) -> None:
        """Run for this much *simulated* time."""
        start = None
        real = time.time() + seconds + 30
        while time.time() < real:
            msg = m.recv_match(blocking=True, timeout=2)
            if msg is None:
                continue
            k = msg.get_type()
            seen[k] = msg
            if k == "STATUSTEXT":
                notes.append(msg.text)
            if hasattr(msg, "time_boot_ms"):
                clock["t"] = msg.time_boot_ms / 1000
                start = clock["t"] if start is None else start
            if each and each(msg):
                return
            if start is not None and clock["t"] - start >= seconds:
                return

    for msg_id, hz in ((mav.MAVLINK_MSG_ID_SIM_STATE, 20), (mav.MAVLINK_MSG_ID_ATTITUDE, 20), (mav.MAVLINK_MSG_ID_LOCAL_POSITION_NED, 10),
                       (mav.MAVLINK_MSG_ID_BATTERY_STATUS, 4), (mav.MAVLINK_MSG_ID_EKF_STATUS_REPORT, 4), (mav.MAVLINK_MSG_ID_OPTICAL_FLOW, 5),
                       (mav.MAVLINK_MSG_ID_SERVO_OUTPUT_RAW, 5), (mav.MAVLINK_MSG_ID_SYS_STATUS, 4)):  # fmt: skip
        m.mav.command_long_send(1, 1, mav.MAV_CMD_SET_MESSAGE_INTERVAL, 0, msg_id, 1e6 / hz, 0, 0, 0, 0, 0)

    # Did the firmware take every line of the file?
    wrong = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        name, want = line.split(",")
        got = _read_param(m, name)
        if got is None:
            wrong.append(f"{name} is unknown to ArduPilot {VERSION}")
        elif name not in SIM_ONLY and abs(got - float(want)) > 1e-3 * max(1, abs(float(want))):
            wrong.append(f"{name} should be {want}, reads {got:g}")

    # The way ArduPilot flies on flow alone: take off in altitude hold, then switch to position hold.
    m.mav.set_gps_global_origin_send(1, int(55.6761e7), int(12.5683e7), 10000, 0)
    stick = {"thr": 1000}

    def hold_stick(msg=None) -> bool:
        m.mav.rc_channels_override_send(1, 1, 1500, 1500, stick["thr"], 1500, 0, 0, 0, 0)
        return False

    m.set_mode("ALT_HOLD")
    result = {"params_wrong": wrong, "armed": False, "took_off": False, "landed": False}
    for _ in range(20):
        hold_stick()
        m.mav.command_long_send(1, 1, mav.MAV_CMD_COMPONENT_ARM_DISARM, 0, 1, 0, 0, 0, 0, 0, 0)
        pump(3, hold_stick)
        if m.motors_armed():
            result["armed"] = True
            break
    if not result["armed"]:
        return result | {"notes": notes[-8:]}

    truth: list[tuple[float, float, float]] = []
    lean, amps, rates = [], [], []

    def watch(msg) -> bool:
        k = msg.get_type()
        if k == "SIM_STATE":
            lat, lon = getattr(msg, "lat_int", 0) / 1e7 or msg.lat, getattr(msg, "lon_int", 0) / 1e7 or msg.lon
            truth.append(((lat - 55.6761) * 111_320, (lon - 12.5683) * 62_800, msg.alt - 10))
            hold_stick()
        elif k == "ATTITUDE":
            lean.append(hypot(msg.roll, msg.pitch) * 57.3)
            rates.append(hypot(msg.rollspeed, msg.pitchspeed) * 57.3)
        elif k == "SYS_STATUS" and msg.current_battery >= 0:
            amps.append(msg.current_battery / 100)
        return False

    stick["thr"] = 1700
    pump(15, lambda msg: watch(msg) or (bool(truth) and truth[-1][2] > HEIGHT_M * 0.9))
    stick["thr"] = 1500
    result["took_off"] = bool(truth) and truth[-1][2] > 0.6 * HEIGHT_M
    result["max_lean_takeoff_deg"] = round(max(lean, default=0), 1)
    if not result["took_off"]:
        return result | {"height_m": round(truth[-1][2], 2) if truth else None, "notes": notes[-8:]}
    pump(3, watch)
    if holds:
        m.set_mode("LOITER")
    pump(4, watch)
    result["position_hold"] = m.flightmode == "LOITER" if holds else None
    for x in (truth, lean, amps, rates):
        x.clear()
    pump(HOLD_S, watch)
    x0, y0, _ = truth[0]
    result |= {
        "drift_m": round(max(hypot(x - x0, y - y0) for x, y, _ in truth), 2),
        "height_error_m": round(max(abs(z - truth[0][2]) for *_, z in truth), 2),
        "max_lean_deg": round(max(lean), 1), "rate_rms_dps": round((sum(r * r for r in rates) / len(rates)) ** 0.5, 1),
        "hover_a": round(sum(amps) / len(amps), 2) if amps else None,
    }  # fmt: skip
    m.set_mode("LAND")
    pump(25, lambda msg: msg.get_type() == "HEARTBEAT" and not m.motors_armed())
    result["landed"] = not m.motors_armed()
    return result | {"notes": notes[-8:]}


def _read_param(m, name: str) -> float | None:
    for _ in range(3):
        m.mav.param_request_read_send(1, 1, name.encode(), -1)
        end = time.time() + 1.5
        while time.time() < end:
            msg = m.recv_match(type="PARAM_VALUE", blocking=True, timeout=0.5)
            if msg and msg.param_id == name:
                return msg.param_value
    return None


def verdict(r: dict) -> tuple[bool, str]:
    if r["params_wrong"]:
        return False, "; ".join(r["params_wrong"][:4])
    if not r["armed"]:
        return False, "It refused to arm: " + "; ".join(r.get("notes", [])[-3:])
    if not r["took_off"]:
        return False, f"It didn't reach hover height. Largest lean {r['max_lean_takeoff_deg']}°."
    if r["position_hold"] is False:
        return False, "It wouldn't switch to position hold: " + "; ".join(r["notes"][-3:])
    if (r["position_hold"] and r["drift_m"] > MAX_DRIFT_M) or r["height_error_m"] > 0.3 or r["max_lean_deg"] > 15:
        return False, f"It flew badly: {r['drift_m']} m of drift, {r['max_lean_deg']}° of lean."
    if r["rate_rms_dps"] > MAX_SHAKE_DPS:
        return False, f"It shakes at {r['rate_rms_dps']}°/s in still air. The gains are too strong."
    if not r["landed"]:
        return False, "It didn't land and disarm."
    held = f"held its place for {HOLD_S} s within {r['drift_m'] * 100:.0f} cm on optical flow" if r["position_hold"] else (
        f"held its height for {HOLD_S} s. It has no position sensor, so it drifts")
    return True, f"Took off, {held}, landed. Drew {r['hover_a']} A."
