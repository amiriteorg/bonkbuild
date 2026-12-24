# The parts list

Motors, servos, ESCs, motor controllers, actuators, thrusters, controller boards, encoders, fans, batteries, chargers, sensors, displays, chips, connectors, screws, nuts, pins, inserts, bearings, steel, aluminium and carbon tubes, extrusions, rails, lead screws, springs, magnets, hinges, pumps, solar panels, heat sinks, propellers, wheels and gears: what they do, how big and heavy they are, what they cost and which page says so.

```sh
bonkbuild library find "gearmotor 12V 100 rpm under $40"
bonkbuild library find "M3x12 countersunk" -n 5
bonkbuild library show iso10642-m3x12
bonkbuild library add "2.9 inch e-paper display with SPI" --model claude-code
bonkbuild library update
```

On the page it is behind "Parts". The step that draws new things picks from it, see [THINGS.md](THINGS.md).

## Where it comes from

| List | What | Read |
|---|---|---|
| `standards` | Screws, nuts, washers, inserts, bearings and O-rings in standard sizes, from the tables of [bd_warehouse](https://github.com/gumyr/bd_warehouse) (Apache-2.0). Weights are worked out from the shape in steel | every week |
| `jlc` | Chips, resistors, connectors, switches, sensors and other small parts that JLCPCB has in stock, from the [database of CDFER and yaqwsx](https://github.com/CDFER/jlcpcb-parts-database) (MIT). Of each kind we keep the ones most in stock, about 9,000 of the hundreds of thousands there | every week |
| `dynamixel` | Smart servos, from the data files behind the [ROBOTIS e-Manual](https://emanual.robotis.com/docs/en/dxl/) | every week |
| `apc` | Every APC propeller, from the [data file](https://www.apcprop.com/technical-information/file-downloads/) on their page | every week |
| `pololu` | Gearmotors, steppers, drivers, encoders, regulators, sensors and wheels, from the specification tables of [Pololu](https://www.pololu.com) | every month |
| `gobilda` | Gearmotors, servos, controllers, batteries, bearings, gears, belts, hubs and wheels, from the specification tables of [goBILDA](https://www.gobilda.com) | every month |
| `tmotor` | Brushless motors, ESCs and propellers for larger drones, from the specification tables of [T-Motor](https://store.tmotor.com). Over a hundred motors come with the thrust and the power that T-Motor measured with real propellers | every month |
| `thobby` | Motors for small, fast drones with what they pulled on T-Motor's bench, and the propellers for them, from [T-Motor's shop for small drones](https://www.ligpower.com) | every month |
| `iflight` | Motors, ESCs, flight controllers and propellers for small drones, and gimbal motors, from [iFlight](https://shop.iflight.com) | every month |
| `gensace` | LiPo batteries from 180 mAh to 30 Ah and chargers, with size, weight, plug and most current, from [Gens ace and Tattu](https://genstattu.com) | every month |
| `cubemars` | Actuators for robot joints, frameless and gimbal motors, and underwater thrusters, from [CubeMars](https://www.cubemars.com) | every month |
| `servocity` | Gearmotors, servos, linear actuators, motor controllers, bearings, couplers, sprockets and wheels, many in inches, from [ServoCity](https://www.servocity.com) | every month |
| `samesky` | Rotary encoders, fans, blowers, Peltier modules, heat sinks, speakers, buzzers, microphones, relays, switches, potentiometers, connectors, steppers and ultrasonic sensors, from [Same Sky](https://www.sameskydevices.com), formerly CUI Devices. Of the many that differ only a little, every few get a place | every month |
| `motedis` | Aluminium extrusions and tubes by the meter, linear rails and carriages, shafts, lead screws and their nuts, timing belts, slot nuts, brackets, hinges, castors and feet, from [Motedis](https://www.motedis.com) | every month |
| `dfrobot` | Sensors, displays, controller boards, small motors, pumps, solar chargers, cameras and other modules, with voltage, current and interface, from [DFRobot](https://www.dfrobot.com) | every month |
| `springs` | Springs to press, pull and turn, with stiffness and the most they take, from [Lee Spring](https://www.leespring.com). About 1,300, taken evenly from thousands. Their weight is worked out from the wire, and they have no price here | every month |
| `magnets` | Neodymium and ferrite magnets and pot magnets with the weight they hold, from [supermagnete](https://www.supermagnete.de) | every month |
| `cells` | Single 18650, 21700, LiFePO4, NiMH and button cells with capacity and the most current, from [NKON](https://www.nkon.nl) | every month |
| `bluerobotics` | What goes under water: watertight tubes, domes and end caps with the depth they are made for, thrusters with their thrust and their weight in water, lights, cable glands, tethers, leak and depth sensors, floats and ballast, from [Blue Robotics](https://bluerobotics.com) | every month |
| `carbon` | Tubes, rods, strips and box sections of carbon fibre, from [Easy Composites](https://www.easycomposites.eu) | every month |
| `solar` | Small solar panels for outdoors, from [Voltaic Systems](https://voltaicsystems.com) | every month |
| `profiles` | Steel tubes, beams, channels and angles up to 200 mm, and T-slot and V-slot extrusions, from the tables of [BOLTS](https://github.com/boltsparts/boltsparts) (LGPL-2.1). One entry is one meter. Weights are worked out from the section and agree with the standards | every week |
| `fasteners` | Dowel pins, spring pins, clevis pins, split pins, set screws, shoulder screws, wood screws, lock nuts, wing nuts and T-slot nuts, from the tables of [FreeCAD's Fasteners workbench](https://github.com/shaise/FreeCAD_FastenersWB) (LGPL-2.1). Weights are worked out from the shape in steel | every week |
| `boards` | Controller boards with their chip, memory and radio, from the files [PlatformIO](https://github.com/platformio) compiles for them with (Apache-2.0). No sizes and no prices | every week |
| `bonkbuild` | The parts in [`parts_db`](../parts_db). Each number has a quote | when we change it |
| `yours` | What was found on the web for you. It stays on your computer, in `~/.bonkbuild/library` | when you ask |

We take facts: a number, its unit, its name and the link. Not descriptions and not pictures.

Every reader follows a site's `robots.txt`, waits between pages, says what it is, and stops when a site tells it to. That is why some shops are missing. Adafruit's rules exclude its product list, and Holybro, BetaFPV, mjbots, ServoDatabase, RobotShop, HobbyKing, StepperOnline and GetFPV turned our reader away. Parts from there can still come in one at a time, see below.

## How it stays new

A job on GitHub ([`library.yml`](../.github/workflows/library.yml)) runs every Monday, reads what is due and puts the new lists on the branch [`library`](https://github.com/amiriteorg/bonkbuild/tree/library). It never writes to `main`. If a source can't be read, or suddenly has under 70 % of its parts, the old list stays and the run turns red.

bonk.codes reads the lists from that branch. `bonkbuild serve` fetches them when yours are older than a week. `BONKBUILD_OFFLINE=1` turns that off, and `bonkbuild library update` does it by hand.

To read the sources yourself: `bonkbuild library update --read apc dynamixel`. The shops are read side by side, each at its own slow pace, and the slowest takes over an hour.

## What isn't in the list

`bonkbuild library add "…"`, the button "Search the web for it" on the page, and the drawing step look further, with your own Claude Code:

1. The model searches the web and names a page or a data sheet, with a quote for every number.
2. Code opens that page itself. It has to be public and `https`.
3. A number only counts if its quote is on the page and the number is in the quote. Everything else is thrown away.

That proves that the page says it. It doesn't prove that the page is right, or that the shop delivers.

## What to watch out for

- Prices are from the day in the list and in US dollars. They change. Motedis, supermagnete, NKON and Easy Composites ask for euros, and we turn them into dollars at the day's rate of the European Central Bank. Only supermagnete's have tax in them.
- Sources leave things out. When a part has no size, weight or price, the list says so instead of guessing.
- A search looks at words and numbers. "12 V" finds what runs on 12 V, "2 A" what gives at least 2 A. Look at the data sheet before you order.
- JLCPCB's parts are for boards that get soldered. Many are a few millimeters wide.
- Boards, and what Same Sky makes, have no weight and no price here. ServoCity and CubeMars often leave out the size.
- The extrusions from Motedis have no weight, because its pages don't say it. The strength of a magnet is what it holds on thick, bare steel when you pull straight. On paint, thin sheet or sideways it is far less.
- Good lists of small ESCs, valves, relays for large currents, load cells, slip rings, rivets and pneumatic parts are still missing.
