"""The firmware of a system, as an ESPHome file. It needs no code of its own and no server.

Each part brings its own block in `specs.esphome`. Placeholders in it:

    <id>        this part's name in the file; whatever it measures is called <id>_<function>
    <#>         " 2" for the second of a kind, for the names people see
    <addr>      its I2C address
    <every>     how often to measure
    <pin:X>     the controller's pin that its pin X is wired to
    <pwm>       an output for a servo, with everything that line needs
    <lines:WxH> what a screen shows

Rules work on the controller itself, so they go on without Wi-Fi.
"""

from __future__ import annotations

import re

from . import functions as fn
from .schemas import Also, Rule
from .vehicles.system import PULSE, Plan, Unit, awake_s, lasts, nap_min, rule_ok, sleeps, wakes

NOT_NOW = {"pump": 10, "valve": 10, "heater": 0}  # minutes to wait before a dose is repeated while the condition holds
SECRETS = {  # what the firmware asks for by name, and how the example file explains it
    "keypad_code": '"choose at least 6 digits"', "card_id": '"00-00-00-00" # hold your card to the reader, its number then shows up on the page as Last card',
    "music_url": '"http://example.com/stream.mp3" # an MP3 stream, such as your favorite radio station\'s',
}  # fmt: skip


def _numbers(pl: Plan) -> list[tuple[str, str, Unit, str]]:
    """Everything it measures: what people call it, its unit, and where the firmware has it."""
    return [(fn.DOES[k].label if k in fn.DOES else u.part.name, fn.DOES[k].unit if k in fn.DOES else "", u, k) for u in pl.units for k in u.does
            if (k in fn.DOES and fn.DOES[k].group == "sense" and k not in fn.ON_OFF | {"position"}) or k == "knob"
                or (k.startswith("own:") and u.part.links and u.part.links[0].bus == "adc")]  # fmt: skip


def _radio(pl: Plan, u: Unit, name: str) -> str:
    """Sends every number as one line of text. Whoever listens on the same settings can read it."""
    rows = [
        f'            snprintf(text, sizeof(text), "%s {k.removeprefix("own:")}{v.n if v.of > 1 else ""}=%.2f", line.c_str(), id({signal(v, k)}).state); '
            f'line = text;'
        for _, _, v, k in _numbers(pl)
    ]
    for v in pl.units:
        for k in {"door", "motion", "presence"} & set(v.does):
            tag, state = f"{k}{v.n if v.of > 1 else ''}", signal(v, k) + ("_seen" if v is wakes(pl) else "")
            rows.append(f'            line += id({state}).state ? " {tag}=1" : " {tag}=0";')
    every = "60min" if sleeps(pl) else f"{pl.spec.report_every_min or 5:g}min"
    wait = max(5, round(awake_s(pl) - 8)) if sleeps(pl) else 60
    return (f"interval:\n  - interval: {every} # what it measured, over the radio\n    startup_delay: {wait}s\n    then:\n      - sx127x.send_packet:\n     "
        f"     id: {u.id}_lora\n"
            f"          data: !lambda |-\n            char text[240]; std::string line = \"{slug(name)}\";\n" + "".join(r + "\n" for r in rows)
            + "            return std::vector<uint8_t>(line.begin(), line.end());\n")  # fmt: skip


def slug(name: str) -> str:
    name = name.split(", on ")[0]
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:28].strip("-") or "system"


def firmware(pl: Plan, name: str) -> dict[str, str]:
    """The files for `esphome run firmware.yaml`."""
    name = _clean(name)
    rules = [r for r in pl.spec.rules if not rule_ok(pl.spec, r)]
    out: dict[str, list[str]] = {}
    seen: set[str] = set()
    for u in pl.units:
        _merge(out, _named(_block(pl, u, rules), u, seen))
    if pl.hub:
        text = pl.hub.s.esphome.replace("<id>", "servo_board").replace("<addr>", f"0x{pl.hub_addr or 0x40:02X}").replace("servo_board_hub", "servo_board")
        _merge(out, text.replace("    frequency", "    i2c_id: bus_a\n    frequency"))
    for i, r in enumerate(rules):
        _merge(out, _rule(pl, i + 1, r))
    times = out.pop("on_time", [])
    if times or any(a.when == "clock" for r in rules for a in r.also):  # ESPHome takes one clock, with every time under it
        _merge(out, "time:\n  - platform: sntp\n    id: now\n" + ("    on_time:\n" + "".join(times) if times else ""))
    for u in pl.units:
        if "lora" in u.does:
            _merge(out, _radio(pl, u, name))
    for u in pl.units:
        if "paper" in u.does:
            _merge(out, _draw_paper(pl, u))
    text = "".join(x for v in out.values() for x in v)
    asks = [k for k in SECRETS if f"${{{k}}}" in text]
    head = _head(pl, name, out, asks, "${remote_button}" in text)
    body = "\n".join(f"{k}:\n" + "".join(v) for k, v in out.items())
    if any("camera" in u.does for u in pl.units):
        body += LOOK
    return {
        "firmware.yaml": re.sub(r'(?<=name: ")[^"\n]+', lambda m: _fit(m[0]), head + body),
        "secrets.example.yaml": "\n".join([
            "# Fill these in and save it as secrets.yaml. Never share that file.",
            'wifi_ssid: "your Wi-Fi"', 'wifi_password: "its password"',
            'device_password: "choose at least 8 characters" # for its page (user name admin), its own Wi-Fi and updates',
            *(f"{k}: {SECRETS[k]}" for k in asks), ""]),
    }  # fmt: skip


LOOK = """
# The camera on a page of its own, without Home Assistant: take the # away. There is no password, everyone on your Wi-Fi can look.
# esp32_camera_web_server:
#   - port: 8080
#     mode: stream
#   - port: 8081
#     mode: snapshot
"""


def _draw_paper(pl: Plan, u: Unit) -> str:
    """Once everything has been measured, and then seldom: every change makes it flicker."""
    wait, every = (awake_s(pl) - 7, 1440.0) if sleeps(pl) else (20, max(3, pl.spec.report_every_min or 5))
    return f"interval:\n  - interval: {every:g}min\n    startup_delay: {wait:.0f}s\n    then:\n      - component.update: {signal(u, 'paper')}\n"


def _head(pl: Plan, name: str, body: dict[str, list[str]], asks: list[str], remote: bool) -> str:
    c, i2c = pl.ctrl.s, pl.ctrl.i2c[0]
    s = [
        f"# {name}",
        "# Made by Bonkbuild. Copy secrets.example.yaml to secrets.yaml, fill it in, and run: esphome run firmware.yaml",
        "# Afterwards it has its own page at http://" + slug(name) + ".local, and Home Assistant finds it by itself.",
        "",
        *(["substitutions:", *(f"  {k}: !secret {k}" for k in asks),
            *(['  remote_button: "-1" # -1 is any button'] if remote else []), ""] if asks or remote else []),
        "esphome:",
        f"  name: {slug(name)}",
        f'  friendly_name: "{_clean(name)[:60]}"',
        *(
            ["  on_shutdown:", *(f"    - sx127x.set_mode_sleep: {u.id}_lora" for u in pl.units if "lora" in u.does)]
            if any("lora" in u.does for u in pl.units)
            else []
        ),
        "",
        "esp32:",
        f"  board: {c.board}",
        "  framework:",
        "    type: esp-idf",
        *(["", "psram:", f"  mode: {c.psram}", "  speed: 80MHz"] if c.psram and {"camera", "music", "word"} & {k for u in pl.units for k in u.does} else []),
        "",
        "logger:",
        "api:",
        "  encryption: # Home Assistant sets the key when you add it",
        "  reboot_timeout: 0s # it works without Home Assistant too",
        "ota:",
        "  - platform: esphome",
        "    password: !secret device_password",
        "wifi:",
        "  ssid: !secret wifi_ssid",
        "  password: !secret wifi_password",
        "  reboot_timeout: 0s # the rules go on without Wi-Fi",
        "  ap:",
        '    ssid: "Bonkbuild setup"',
        "    password: !secret device_password",
        "captive_portal:",
        "web_server:",
        "  version: 3",
        "  auth:",
        "    type: digest # the password never travels in the clear",
        "    username: admin",
        "    password: !secret device_password",
        "",
    ]
    if any(x.bus == "i2c" for u in pl.units for x in u.part.links) or pl.hub:
        s += ["i2c:", "  - id: bus_a", f"    sda: {i2c.sda}", f"    scl: {i2c.scl}", "    frequency: 100kHz"]
        if pl.bus2:
            s += ["  - id: bus_b", f"    sda: {pl.bus2[0]}", f"    scl: {pl.bus2[1]}", "    frequency: 100kHz"]
        if c.gate:
            body.setdefault("switch", []).insert(0, f"  - platform: gpio # power of the I2C socket\n    pin: {c.gate}\n    id: i2c_power\n"
                                                    "    internal: true\n    restore_mode: ALWAYS_ON\n    setup_priority: 1200\n")  # fmt: skip
        s.append("")
    if any(x.bus == "spi" for u in pl.units for x in u.part.links):
        s += ["spi:", f"  clk_pin: {c.spi['clk']}", f"  mosi_pin: {c.spi['mosi']}", f"  miso_pin: {c.spi['miso']}", ""]
    if sleeps(pl):
        s += ["deep_sleep:", "  id: nap", f"  run_duration: {awake_s(pl):.0f}s # long enough to measure and to report",
              f"  sleep_duration: {nap_min(pl):g}min"]  # fmt: skip
        if u := wakes(pl):
            door = "door" in u.does
            s += [f"  wakeup_pin: # {'opening or closing the door' if door else 'something that moves'} wakes it",
                  f"    number: {next(iter(u.pins.values()))}", *(["    mode: INPUT_PULLUP"] if door else []), "    allow_other_uses: true",
                  f"  wakeup_pin_mode: {'INVERT_WAKEUP' if door else 'KEEP_AWAKE'}"]  # fmt: skip
        s.append("")
    if "display" in body:
        s.append("font:")
        for font, size in (("text_font", 28 if any("color_screen" in u.part.provides for u in pl.units) else 13), ("paper_font", 20)):
            if any(f"id({font})" in x for x in body["display"]):
                s += ['  - file: "gfonts://Roboto"', f"    id: {font}", f"    size: {size}",
                      '    glyphs: "!%()+,-./0123456789:<>=?ABCDEFGHIJKLMNOPQRSTUVWXYZ abcdefghijklmnopqrstuvwxyz°²³µ"']  # fmt: skip
        s.append("")
    return "\n".join(s) + "\n"


def _fit(s: str, most: int = 112) -> str:
    """ESPHome takes names of 120 bytes at most."""
    return s if len(s.encode()) <= most else s.encode()[: most - 3].decode(errors="ignore").rstrip() + "…"


def _clean(s: str) -> str:
    """Names come from people, and from links other people send. They end up between quotes and in comments, so nothing in
    them may end a line or a string, or start one of ESPHome's substitutions."""
    return re.sub(r"[\"\\$<>{}\x00-\x1f\x7f-\x9f\u2028\u2029]", "", s)


# -------------------------------------------------------------------------------- parts


def _block(pl: Plan, u: Unit, rules: list[Rule]) -> str:
    if u.part.id.startswith("own_") and u.part.category == "module":
        text = _own(u)
    elif u.part.category == "load":
        text = _load(u)
    else:
        text = u.part.s.esphome_for.get("+".join(sorted(u.does)), u.part.s.esphome)
    busy = any(r.when in u.does for r in rules)
    every = "5s" if sleeps(pl) else "10s" if busy or not pl.spec.report_every_min else f"{pl.spec.report_every_min:g}min"
    if u.addr is not None:
        text = text.replace("<addr>", f"0x{u.addr:02X}\n    i2c_id: bus_{'b' if u.bus else 'a'}")
    text = text.replace("<every>", every)
    text = re.sub(r"<pin:([^>]+)>", lambda m: u.pins.get(m[1], "GPIO0"), text)
    if "<pwm>" in text:
        how = (
            f"pca9685\n    pca9685_id: servo_board\n    channel: {u.hub}"
            if u.hub is not None
            else f"ledc\n    pin: {next(iter(u.pins.values()), 'GPIO0')}\n    frequency: 50Hz"
        )
        text = text.replace("<pwm>", how)
    if m := re.search(r"<lines:(\d+)x(\d+)>\n", text):
        text = text.replace(m[0], _screen(pl, int(m[1]), int(m[2])))
    if u is wakes(pl):
        text = re.sub(r"pin: (GPIO\d+)\n", r"pin:\n      number: \1\n", text, count=1)
        text = re.sub(r"(number: GPIO\d+\n)", r"\1      allow_other_uses: true # it wakes the controller too\n", text, count=1)
        k, what = ("door", "Was opened") if "door" in u.does else ("motion", "Something moved")
        text += (f'  - platform: template # stays on until it sleeps again, or a short visit would be over before the Wi-Fi is there\n    name: "{what}"\n'
                 f"    id: {signal(u, k)}_seen\n    lambda: |-\n      static bool seen = false;\n      seen = seen || id({signal(u, k)}).state;\n"
                 "      return seen;\n")  # fmt: skip
    return text.replace("<id>", u.id).replace("<#>", f" {u.n}" if u.of > 1 else "")


def _label(u: Unit) -> str:
    name = u.part.name if u.part.id.startswith("own_") else fn.DOES[u.does[0]].label
    return _clean(name) + (f" {u.n}" if u.of > 1 else "")


def _own(u: Unit) -> str:
    bus = u.part.links[0].bus if u.part.links else ""
    pin, sig, name = next(iter(u.pins.values()), ""), signal(u, u.does[0]), _label(u)
    if bus == "gpio" and u.part.links[0].pins == ["OUT"]:
        return f'binary_sensor:\n  - platform: gpio\n    pin: {pin}\n    name: "{name}"\n    id: {sig}\n'
    if bus == "gpio":
        return f'switch:\n  - platform: gpio\n    pin: {pin}\n    name: "{name}"\n    id: {sig}\n    restore_mode: ALWAYS_OFF\n'
    if bus == "adc":
        return f'sensor:\n  - platform: adc\n    pin: {pin}\n    attenuation: auto\n    name: "{name}"\n    id: {sig}\n    update_interval: <every>\n'
    if bus == "pwm":
        return (f"output:\n  - platform: ledc\n    pin: {pin}\n    id: {u.id}_out\nlight:\n  - platform: monochromatic\n    output: {u.id}_out\n"
                f'    name: "{name}"\n    id: {sig}\n    restore_mode: ALWAYS_OFF\n    gamma_correct: 1.0\n    default_transition_length: 0s\n')  # fmt: skip
    return ""


def _load(u: Unit) -> str:
    """A switch, a motor or a stepper, by what drives it."""
    s, sig, name, pins = u.part.s, signal(u, u.does[0]), _label(u), list(u.pins.values()) or ["GPIO0", "GPIO0"]
    if s.drive == "switch":
        extra = f"    on_turn_on: # it gets hot, so never longer than this\n      - delay: 10s\n      - switch.turn_off: {sig}\n" if "lock" in u.does else ""
        return f'switch:\n  - platform: gpio\n    pin: {pins[0]}\n    name: "{name}"\n    id: {sig}\n    restore_mode: ALWAYS_OFF\n{extra}'
    if s.drive == "stepper":
        return (f"stepper:\n  - platform: a4988\n    id: {sig}\n    step_pin: {pins[0]}\n    dir_pin: {pins[1]}\n    max_speed: 400 steps/s\n    "
            f"acceleration: 400\n    deceleration: 400\n"
                f'number:\n  - platform: template\n    name: "{name}"\n    id: {sig}_target\n    min_value: -20000\n    max_value: 20000\n    step: 1\n    '
                    f'initial_value: 0\n    optimistic: true\n'
                f"    set_action:\n      - stepper.set_target:\n          id: {sig}\n          target: !lambda \"return x;\"\n")  # fmt: skip
    one_way = "DIR" in u.pins  # speed on one pin and direction on the other
    outs = [
        f"  - platform: ledc\n    pin: {p}\n    id: {u.id}_{k}\n    frequency: {f}\n" for p, k, f in zip(pins, ("a", "b"), ("20kHz", "20kHz"), strict=False)
    ]
    if one_way:
        outs[1] = f"  - platform: gpio\n    pin: {u.pins['DIR']}\n    id: {u.id}_b\n"
        outs[0] = f"  - platform: ledc\n    pin: {u.pins['PWM']}\n    id: {u.id}_a\n    frequency: 20kHz\n"
    if "push" in u.does:
        stop = f"      - output.turn_off: {u.id}_a\n      - output.turn_off: {u.id}_b\n"

        def go(on: str, off: str, level: str) -> str:
            start = f"      - output.turn_off: {off}\n" if not one_way else f"      - output.turn_{level}: {u.id}_b\n"
            drive = f"{u.id}_a" if one_way else on
            return (
                start
                + "".join(f"      - output.set_level: {{id: {drive}, level: {p}%}}\n      - delay: 170ms\n" for p in (35, 60, 80))
                + f"      - output.set_level: {{id: {drive}, level: 100%}}\n"
            )

        secs = round(s.ratings.get("mm", 100) / s.ratings.get("mm_s", 10) * 1.1 + 1)
        return ("output:\n" + "".join(outs) + f'cover:\n  - platform: time_based\n    name: "{name}"\n    id: {sig}\n    has_built_in_endstop: true\n'
                f"    open_duration: {secs}s\n    close_duration: {secs}s\n    open_action:\n{go(f'{u.id}_a', f'{u.id}_b', 'on')}    "
                    f"close_action:\n{go(f'{u.id}_b', f'{u.id}_a', 'off')}"
                f"    stop_action:\n{stop}")  # fmt: skip
    if one_way:
        kind = f"  - platform: speed\n    output: {u.id}_a\n    direction_output: {u.id}_b\n"
    else:
        kind = f"  - platform: hbridge\n    pin_a: {u.id}_a\n    pin_b: {u.id}_b\n    decay_mode: slow\n"
    return "output:\n" + "".join(outs) + f'fan:\n{kind}    name: "{name}"\n    id: {sig}\n    restore_mode: ALWAYS_OFF\n'


def signal(u: Unit, does: str) -> str:
    return f"{u.id}_{does.removeprefix('own:')}"


def _screen(pl: Plan, w: int, h: int) -> str:
    """One line per number, as many as fit."""
    rows = _numbers(pl)
    step, font = {240: (40, "text_font"), 250: (24, "paper_font")}.get(w, (15, "text_font"))
    short = {"Air temperature": "Air", "Temperature of a liquid or a thing": "Probe", "Very high temperature": "Hot", "Smells and fumes": "Smells",
        "Soil moisture": "Soil",
             "Carbon monoxide": "CO", "Leaking gas": "Gas", "pH of a liquid": "pH", "Color of a thing": "Color", "Voltage and current": "Power",
             "Tilt and shaking": "Tilt"}  # fmt: skip
    out = []
    for i, (label, unit, u, k) in enumerate(rows[: h // step]):
        digits = 0 if k in ("co2", "light", "voc", "soil", "knob", "pressure", "color", "co", "gas", "loud") else 1
        text = _clean(short.get(label, label) + (f" {u.n}" if u.of > 1 else ""))
        out.append(f'      it.printf(2, {i * step}, id({font}), "{text}: %.{digits}f {unit.replace("%", "%%")}", id({signal(u, k)}).state);')
    if not out:
        out = [f'      it.print(2, 2, id({font}), "{_clean("Ready")}");']
    return "\n".join(out) + "\n"


# -------------------------------------------------------------------------------- rules


def _do(pl: Plan, u: Unit, does: str, on: bool) -> list[str]:
    """The action that starts or stops it."""
    s = signal(u, does)
    if does == "lights":
        return [f"light.turn_on: {{id: {s}, brightness: 60%}}" if on else f"light.turn_off: {s}"]
    if does == "music":
        return [f'media_player.play_media: {{id: {s}, media_url: "${{music_url}}", announcement: true}}'
            if on else f"media_player.stop: {{id: {s}, announcement: true}}"]
    if does in ("buzzer", "speaker"):
        return [f'rtttl.play: {{id: {s}, rtttl: "beep:d=8,o=6,b=120:c,p,c,p,c"}}' if on else f"rtttl.stop: {{id: {s}}}"]
    if u.part.category == "load":
        drive = u.part.s.drive
        if "push" in u.does:
            return [f"cover.{'open' if on else 'close'}: {s}"]
        if drive == "stepper":
            return [f"stepper.set_target: {{id: {s}, target: {200 if on else 0}}}"]
        return [f"fan.turn_{'on' if on else 'off'}: {s}" if drive == "hbridge" else f"switch.turn_{'on' if on else 'off'}: {s}"]
    if _servo(u):
        return [f"servo.write: {{id: {s}, level: {100 if on else 0}%}}" if does == "spin" else f"servo.write: {{id: {s}, level: {100 if on else -100}%}}"]
    if u.part.links and u.part.links[0].bus == "pwm":
        return [f"light.turn_{'on' if on else 'off'}: {s}"]
    return [f"switch.turn_{'on' if on else 'off'}: {s}"]


def _servo(u: Unit) -> bool:
    return any("servo" in x.role for x in u.part.links)


def _dial(pl: Plan, n: int, r: Rule) -> str:
    """A knob goes from 0 to 100, a joystick from -100 to 100. Its second axis turns the second of what it moves."""
    src = next(u for u in pl.units if r.when in u.does)
    stick, out = r.when == "joystick", ""
    for i, u in enumerate(u for u in pl.units if r.then in u.does):
        axis = signal(src, r.when) + ("_y" if stick and i % 2 else "")
        s, way = signal(u, r.then), "x / 100.0f" if stick else "x / 50.0f - 1.0f"
        if r.then == "lights":
            act = f'light.control: {{id: {s}, state: !lambda "return fabsf(x) > 2.0f;", brightness: !lambda "return fabsf(x) / 100.0f;"}}'
        elif _servo(u):
            act = f'servo.write: {{id: {s}, level: !lambda "return {way};"}}'
        elif r.then == "music":
            act = f'media_player.volume_set: {{id: {s}, volume: !lambda "return fabsf(x) / 100.0f;"}}'
        else:
            back = ', direction: !lambda "return x < 0 ? fan::FanDirection::REVERSE : fan::FanDirection::FORWARD;"' if stick else ""
            act = f'fan.turn_on: {{id: {s}, speed: !lambda "return (int) fabsf(x);"{back}}}'
        out += f"  - platform: copy # Rule {n}\n    source_id: {axis}\n    id: rule_{n}_{i + 1}\n    internal: true\n    on_value:\n      - {act}\n"
    return "sensor:\n" + out


def _rule(pl: Plan, n: int, r: Rule) -> str:
    """A yes or no that is worked out on the controller, and what follows from it."""
    if r.is_ == "sets":
        return _dial(pl, n, r)
    todo = [u for u in pl.units if r.then in u.does]
    on = [a for u in todo for a in _do(pl, u, r.then, True)]
    off = [a for u in todo for a in _do(pl, u, r.then, False)]
    secs = lasts(r)
    only = " && ".join(_also(pl, a) for a in r.also)
    text = f"Rule {n}: {_when(pl, r)}{''.join(' and ' + fn.too(pl.spec, a) for a in r.also)}, {_lower(fn.label(pl.spec, r.then))}"
    text += (f" for {secs:g} s" if secs else "")
    stay = sleeps(pl) and secs

    def lines(xs: list[str], pad: int) -> str:
        return "".join(f"{' ' * pad}- {x.replace(chr(10), chr(10) + ' ' * pad)}\n" for x in xs)

    timed = (["deep_sleep.prevent: nap"] if stay else []) + on + [f"delay: {secs or PULSE:g}s"] + off + (["deep_sleep.allow: nap"] if stay else [])
    if only and r.when in fn.TIMERS:
        timed = [f"if:\n    condition:\n      lambda: 'return {only};'\n    then:\n" + "".join(f"      - {x}\n" for x in timed).rstrip("\n")]
    if r.when == "clock":
        h, m = int(r.value or 0) % 24, round(((r.value or 0) % 1) * 60) % 60
        return f"on_time:\n      # {_clean(text)}\n      - seconds: 0\n        minutes: {m}\n        hours: {h}\n        then:\n{lines(timed, 10)}"
    if r.when == "every":
        return f"interval:\n  - interval: {r.value or 60:g}min # {_clean(text)}\n    startup_delay: 10s\n    then:\n{lines(timed, 6)}"
    test = " || ".join(_test(u, r) for u in pl.units if r.when in u.does)
    ready = _ready(pl, r)
    if only:  # once it is on it stays on until the first condition ends, or a lamp that makes the room bright would switch itself off
        test = f"({test}) && (id(rule_{n}).state || ({only}))" if _event(pl, r) else f"({test}) && {only}"
    out = f'binary_sensor:\n  - platform: template\n    name: "{_clean(text)}"\n    id: rule_{n}\n    lambda: |-\n{ready}      return {test};\n'
    if not (secs and _event(pl, r)) or (w := wakes(pl)) and r.when in w.does:  # a dry soil counts when it starts, a power cut is no visitor
        out += "    trigger_on_initial_state: true\n"
    if r.when not in fn.ON_OFF and not r.when.startswith("own:"):
        out += "    filters:\n      - delayed_on_off: 2s # so it doesn't flicker around the limit\n"
    alarm = r.when in ("co", "gas")  # keeps going until the air is clean
    if secs and (r.then in NOT_NOW or alarm):
        wait = NOT_NOW.get(r.then, 0) or alarm
        again = [*timed, "delay: 15s" if alarm else f"delay: {wait}min"] if wait and not sleeps(pl) else timed
        body = (
            f"      - while: # another dose as long as it is still needed\n          condition:\n            binary_sensor.is_on: rule_{n}\n          "
                f"then:\n{lines(again, 12)}"
            if not sleeps(pl) and wait
            else lines(timed, 6)
        )
        return out + "    on_press:\n" + body
    if secs:
        return out + "    on_press:\n" + lines(timed, 6)
    return out + "    on_press:\n" + lines(on, 6) + "    on_release:\n" + lines(off, 6)


def _event(pl: Plan, r: Rule) -> bool:
    """Yes or no, not a number."""
    return r.when in fn.ON_OFF or any(o.connects == "input" and "own:" + o.slug == r.when for o in pl.spec.own_parts)


def _also(pl: Plan, a: Also) -> str:
    """Yes or no, in C++. Unknown counts as no."""
    if a.when == "clock":
        start, end = (round((x or 0) * 60) % 1440 for x in (a.value, a.until))
        end = end or 1440
        now, both = "id(now).now().hour * 60 + id(now).now().minute", "&&" if start <= end else "||"
        return f"(id(now).now().is_valid() && ({now} >= {start} {both} {now} < {end}))"
    tests = " || ".join(_test(u, a) for u in pl.units if a.when in u.does)
    return f"!({tests})" if a.is_ == "off" else f"({tests})"


def _ready(pl: Plan, r: Rule) -> str:
    if _event(pl, r):
        return ""
    first = next(u for u in pl.units if r.when in u.does)
    return f"      if (isnan(id({signal(first, r.when)}).state)) return {{}};\n"


def _test(u: Unit, r: Rule | Also) -> str:
    s = f"id({signal(u, r.when)}).state"
    if r.value is None or r.is_ in ("on", "off"):
        return s
    v = f"{r.value:g}"
    return f"{s} {'>' if r.is_ == 'above' else '<'} {v}{'f' if '.' in v else '.0f'}"


def _when(pl: Plan, r: Rule) -> str:
    name = fn.label(pl.spec, r.when)
    if r.when == "clock":
        return f"at {int(r.value or 0) % 24}:{round(((r.value or 0) % 1) * 60) % 60:02d}"
    if r.when == "every":
        return f"every {r.value or 60:g} min"
    if r.value is None or r.is_ == "on":
        return name
    return f"{name} {r.is_} {r.value:g}"


def _lower(s: str) -> str:
    return s if s[:2].isupper() else s[0].lower() + s[1:]


# ------------------------------------------------------------------------------ joining


def _named(text: str, u: Unit, seen: set[str]) -> str:
    """ESPHome refuses two things with one name. The second says which part it comes from."""

    def one(m: re.Match) -> str:
        name = m[2]
        if name.lower() in seen:
            name = f"{name}, {_clean(u.part.name.split(' ')[0])}"
        seen.add(name.lower())
        return f'{m[1]}name: "{name}"'

    return re.sub(r'(?m)^(\s+(?:- )?)name: "([^"]*)"', one, text)


def _merge(out: dict[str, list[str]], text: str) -> None:
    """Blocks from many parts, joined under one heading each."""
    head = None
    for line in text.splitlines(keepends=True):
        if m := re.match(r"([a-z0-9_]+):\s*$", line):
            head = m[1]
            out.setdefault(head, [])
        elif line.strip():
            if head is None:
                raise ValueError(f"firmware block starts in the middle: {line!r}")
            out[head].append(line)
