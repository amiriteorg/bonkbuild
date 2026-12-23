# Bonkbuild

Say what you want to build: a drone, a robot, a plant waterer, a bookshelf, a spare part, or something that doesn't exist yet. Bonkbuild picks real parts, works out the rest, checks that it fits together, holds and wires up, and gives you the drawings, the files and the shopping list. What nobody has built before says so, with the questions that are still open and what to test first.

![The page with a designed drone](docs/page.png)

Bonkbuild belongs to [Bonk](https://github.com/amiriteorg/bonk), which simulates robots in rooms you scanned.

**Nothing designed here has been built yet.** The checks are calculations and simulations. Every design comes with a list of bench tests, and it only counts as approved once a person has measured them and signed.

## Start

Try it at [bonk.codes](https://bonk.codes). It runs in your browser and does everything except the design step. For that, install it with Python 3.11 or newer:

```sh
pip install -e ".[design,strength,sim]"
bonkbuild serve          # http://127.0.0.1:8787
```

To let your own Claude or ChatGPT plan draw what nobody has drawn yet, start it like this:

```sh
uvx --from "bonkbuild[agents] @ git+https://github.com/amiriteorg/bonkbuild" bonkbuild serve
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
| `robot.urdf`, `robot.mjcf.xml` | Models for ROS, Bonk and MuJoCo. Vehicles and arms only |
| `verified_build.json` | All of it, for other programs |
| `thing.step` | Things that are printed, sawn or new: every piece as a CAD solid, for Fusion, FreeCAD, Onshape or a workshop. Needs `pip install -e ".[design]"` |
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

## Any other machine

```sh
bonkbuild build "Water my tomato plants when the soil is dry. Battery, and it should last a month" -o waterer
bonkbuild build "A CO2 monitor with a screen that lights up red above 1200 ppm" -o co2
```

Anything that isn't a vehicle or an arm becomes a system: what it must do, and rules for what happens by itself. Bonkbuild knows 51 functions so far, from soil moisture, gas and fingerprints to cameras, music, pumps, locks and steppers. It picks the controller, the power supply or the solar panel, the converters and the motor drivers around them, gives every wire a pin, and checks voltages, currents, addresses, pins and battery life. A rule can have more than one condition: "but only at night", "unless the window is open". You get a few more things:

| File | |
|---|---|
| `firmware.yaml`, `secrets.example.yaml` | A complete [ESPHome](https://esphome.io) program with your rules in it. They run on the controller, without a server |
| `case.stl`, `lid.stl` | A printable case with a place for every board and openings for screens, plugs and cables |
| `mount_….stl`, `hinge.stl` | With motors: a bracket for each one, and a hinge for a lid or a flap |

Say how heavy the thing is that a motor lifts and how far it sits from the shaft, and the motor is picked to match.

If a part isn't in the list, add your own on the page: its voltage, current, size and how it connects. The circuit is checked with your numbers, and the result says that they are yours. [docs/GAPS.md](docs/GAPS.md) lists what systems can't do.

## Furniture, spare parts and inventions

```sh
bonkbuild build "A bookshelf 80 cm wide and 1.8 m high for heavy books" -o shelf
bonkbuild build "A walking robot with four legs that I control from my phone" --model claude-code -o walker
```

Some things are drawn already and take your sizes. Everything else is designed by a language model, with code checking each step. It traces every wish in your brief, looks up how such a thing is designed (for a boat: hull, stability, speed), draws the circuit, the pieces and the program, and lets code search for better sizes. Every fact needs a quote that code finds on its page. Code follows each wire, builds the shapes, weighs them, looks for collisions and thin walls, works out whether it holds, stands or floats, and compiles the program. What it finds goes back until it works or fails in the open. You get STL and DXF files, a sheet with all sizes, a cutting plan, a KiCad schematic, firmware, and a plan of prototypes. Afterwards you can say what should be different, and only that changes. [docs/THINGS.md](docs/THINGS.md) says how, and how far to trust it.

```sh
bonkbuild papers "Savonius rotor power coefficient experiment"   # what open research papers measured, no language model needed
```

## The parts list

Motors, servos, ESCs, controllers, encoders, batteries, sensors, solar panels, displays, chips, connectors, fans, screws, springs, magnets, bearings, rails, belts, steel, aluminium and carbon tubes, propellers and wheels, more than 27 000 in all, with their numbers, prices and links:

```sh
bonkbuild library find "gearmotor 12V 100 rpm under $40"
bonkbuild library add "2.9 inch e-paper display with SPI" --model claude-code   # searches the web and checks every number on the page
```

It renews itself every week. [docs/LIBRARY.md](docs/LIBRARY.md) says where it comes from.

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

None are needed. A rule-based reader turns goals into requirements, and all numbers, boards, pins, firmware and simulation files come from code. With `pip install -e ".[agents]"` and a model you already have, a few small agents help:

| Agent | Reads | May write | Checked by |
|---|---|---|---|
| intake | your goal | requirements, in a fixed schema | the solver |
| shop | your goal | every wish in it, questions to look up, parts to find | wishes must be in your words; numbers it forgot are put back |
| study | web pages it finds | facts for the design | code opens the page itself, and each needs an exact quote with its number |
| circuit | your goal, the facts and the parts | devices, pins and wires | voltages, currents, signal levels, addresses and pins, wire by wire |
| draw | all of that | a drawing in a fixed language of shapes | every shape, weight and sum; mistakes go back to it |
| program | the circuit | firmware | uses every signal, known libraries only, and compiles |
| scout | web pages it finds | facts about a part | code opens the page itself, and each number needs an exact quote |
| auditor | a finished build | an explanation | thrown away if it holds a number the build doesn't |
| designer | words and a picture | one of three shapes, one of four vents | the schema, then every CAD check |
| maintainer | a shop page or datasheet | a draft part | every value needs an exact quote; a person merges it |

The model can be:

| Name | What it uses |
|---|---|
| `claude-code` | your own Claude Code, with the plan it is signed in to |
| `codex` | your own Codex, with the ChatGPT plan it is signed in to |
| `deepseek:deepseek-v4-pro` | the key in `DEEPSEEK_API_KEY` |
| `anthropic:…`, `openai:…`, `google:…`, `openrouter:…` | the key in `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GOOGLE_API_KEY` or `OPENROUTER_API_KEY` |
| `ollama:qwen3:8b` | a model on your own computer |

On the page of `bonkbuild serve`, choose it under the goal. You can paste a key there too; it is kept in memory until you stop the server. In a terminal:

```sh
bonkbuild models                                  # what is ready on this computer
bonkbuild build "..." --model claude-code         # claude-code:opus picks a model, and so does codex:NAME
export BONKBUILD_MODEL=deepseek:deepseek-v4-pro   # for good; any other name Pydantic AI knows works too
```

For a plan, Bonkbuild starts the `claude` or `codex` program you installed and reads its answer. It never asks for the login, reads it or passes it on, and it gives the model no shell and no files. Only the search for parts may use the web. bonk.codes can't use a plan, so it points here. This is for your own use on your own computer: Anthropic doesn't allow [offering Claude logins or routing other people's requests through a plan](https://code.claude.com/docs/en/legal-and-compliance), so if you host Bonkbuild for others, use an API key.

Code checks what a model answers. Amounts that aren't in your goal are taken out, function names that don't exist are sent back, and if nothing usable comes, the built-in reader takes over and the result says so.

Prompts are in [`bonkbuild/prompts`](bonkbuild/prompts), the code in [`bonkbuild/agents.py`](bonkbuild/agents.py). The tests run them against stand-in models. By hand we ran all four against Claude Sonnet and qwen3:8b. The small one slips often. Read what either understood. [GAPS](docs/GAPS.md) says which models are untested.

## Adding a part

Copy a file in [`parts_db`](parts_db), fill it in and list a source for each number with an exact quote. Or draft one from saved page text:

```sh
bonkbuild parts add page.txt --url https://shop.example/part
bonkbuild parts verify     # are our quotes still on the pages?
pytest tests/test_parts.py
```

## More

- [docs/THINGS.md](docs/THINGS.md): furniture, spare parts and inventions, and how they are checked
- [docs/LIBRARY.md](docs/LIBRARY.md): the parts list, its sources and how it stays new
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
node tests/same_shapes.mjs python3                                       # do Python and the browser draw the same?
```

[bonk.codes](https://bonk.codes) is the folder `web/` on Cloudflare: `python scripts/build_web.py && npx wrangler@4 deploy`. Run `python scripts/build_finished.py` first when the first example or the design step changed. The small pictures of the examples come from `node scripts/thumbs.mjs http://127.0.0.1:8787`, with `bonkbuild serve` running.

MIT license. Shapes are built with [Manifold](https://github.com/elalish/manifold) (Apache-2.0). The sources of the parts list are named in [docs/LIBRARY.md](docs/LIBRARY.md). Three 3D models in [`web/models`](web/models) belong to others and keep their own: see [docs/MODELS.md](docs/MODELS.md).
