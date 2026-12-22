# Bonkbuild

Say what a robot must do. Bonkbuild picks real parts, checks that they fit together, wire up and carry their own weight, and links every one to a shop. For some machines it then designs what no shop sells: the circuit board, the printed parts and the firmware, each checked by a separate program. If no drone frame you can buy meets the request, it works out one to print.

![The page with a designed drone](docs/page.png)

Bonkbuild belongs to [Bonk](https://github.com/amiriteorg/bonk), which simulates robots in rooms you scanned.

**Nothing designed here has been built yet.** The checks are calculations and simulations. Every design comes with a list of bench tests, and it only counts as approved once a person has measured them and signed.

## Start

Try it at [bonk.codes](https://bonk.codes). It runs in your browser and does everything except the design step. For that, install it with Python 3.11 or newer:

```sh
pip install -e ".[design,strength,sim]"
bonkbuild serve          # http://127.0.0.1:8787
```

Or without the page:

```sh
bonkbuild build "Small research drone for an indoor swarm of 5, ESP-NOW" -o my-drone
bonkbuild design "Small research drone for an indoor swarm of 5, ESP-NOW" -o my-design \
    --look "faceted, hex vents" --image reference.jpg --mark logo.png
```

`pip install -e .` alone is enough for `build`. The design step gets better with KiCad, PrusaSlicer, ArduPilot's simulator and PlatformIO installed: see [docs/TOOLS.md](docs/TOOLS.md).

## What you get

`build` compares every combination of the parts it knows and writes:

| File | |
|---|---|
| `report.md`, `bom.csv` | Parts with shop links, prices, which numbers we had to fill in, and the order to build it in |
| `wiring.svg`, `wiring.csv` | Every wire, pin to pin |
| `ardupilot.param` or `pins.h` | Settings for the flight controller, or pin numbers for a sketch |
| `robot.urdf`, `robot.mjcf.xml` | Models for ROS, Bonk and MuJoCo |
| `verified_build.json` | All of it, for other programs |
| `machine.glb` | The 3D model, for Blender and most viewers. Only from the page |

If nothing meets the request it says why, shows the closest machine and names the smallest changes that would work. For drones one of them can be "Print the frame yourself". Say "I have a 3D printer" and printed frames compete with bought ones from the start: see [docs/FRAME.md](docs/FRAME.md).

`design` adds:

| Folder | |
|---|---|
| `board/` | A KiCad project, plus the files a board factory asks for |
| `print/` | The canopy, the bracket or the printed frame as STEP, STL and 3MF |
| `model/` | The whole machine as one STEP assembly, every part in place |
| `firmware/` | For the rover: a PlatformIO project |
| `QA.md`, `qa.json` | The quality record |

The design step covers two families so far: drones built around the MicoAir743 V2 with a radio and a compass, and the Romi rover with a TB6612 driver, a Pico 2 W and a lidar. For other machines it says that there is nothing to design.

## Design direction

Words, a picture and a logo change the shape, vents, colors and mark. They can't change a hole, a wall or a gap. Colors are measured from the picture's pixels. Reading shapes from a picture takes a language model (`--llm`); without one, describe them in words.

## The quality record

A design moves up on evidence only:

| State | Means |
|---|---|
| failed | A check or a bench test failed |
| designed | At least one check could not run on this computer |
| machine-checked | Every check ran and passed |
| bench-tested | Every bench test was done and is inside its limits |
| approved | A named person signed |

```sh
bonkbuild qa show my-design
bonkbuild qa measure my-design rail_5v 5.02 --by Ada
bonkbuild qa sign my-design --by Ada
```

A check that could not run can be waived by a person who gives a reason. A failed check can't. Changing any file afterwards sets the record to "changed". It catches slips; it is not a cryptographic signature.

## Language models

None are needed. A rule-based reader turns goals into requirements, and all numbers, boards, pins, firmware and simulation files come from code. With `pip install -e ".[agents]"` and a key, four small agents help:

| Agent | Reads | May write | Checked by |
|---|---|---|---|
| intake | your goal | requirements, in a fixed schema | the solver |
| auditor | a finished build | an explanation | thrown away if it holds a number the build doesn't |
| designer | words and a picture | one of three shapes, one of four vents | the schema, then every CAD check |
| maintainer | a shop page or datasheet | a draft part | every value needs an exact quote; a person merges it |

```sh
export ANTHROPIC_API_KEY=...
export BONKBUILD_MODEL=anthropic:claude-sonnet-5-5   # the default; anything Pydantic AI knows works
bonkbuild build "..." --llm
```

Prompts are in [`bonkbuild/prompts`](bonkbuild/prompts), the code in [`bonkbuild/agents.py`](bonkbuild/agents.py). The tests run them against stand-in models. They have not been run against a live model yet.

## Adding a part

Copy a file in [`parts_db`](parts_db), fill it in and list a source for each number with an exact quote. Or draft one from saved page text:

```sh
bonkbuild parts add page.txt --url https://shop.example/part
bonkbuild parts verify     # are our quotes still on the pages?
pytest tests/test_parts.py
```

## More

- [docs/PHYSICS.md](docs/PHYSICS.md): the formulas and every assumed constant
- [docs/FRAME.md](docs/FRAME.md): the printed drone frame
- [docs/MODELS.md](docs/MODELS.md): where the shapes in the 3D view come from, and whose models we use
- [docs/TOOLS.md](docs/TOOLS.md): outside programs and how to install them
- [docs/GAPS.md](docs/GAPS.md): what it doesn't know, doesn't check or gets wrong

## Working on it

```sh
pip install -e ".[design,strength,sim,agents,dev]"
ruff check . && pytest
python scripts/build_web.py && node tests/web_smoke.mjs                  # the page without a server
node tests/web_smoke.mjs https://bonk.codes/                             # the page as it is online
node tests/design_smoke.mjs http://127.0.0.1:8787 picture.png logo.png   # with `bonkbuild serve` running
```

[bonk.codes](https://bonk.codes) is the folder `web/` on Cloudflare: `python scripts/build_web.py && npx wrangler@4 deploy`. Run `python scripts/build_finished.py` first when the first example or the design step changed.

MIT license. Three 3D models in [`web/models`](web/models) belong to others and keep their own: see [docs/MODELS.md](docs/MODELS.md).
