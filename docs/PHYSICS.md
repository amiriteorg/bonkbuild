# Physics

The code is [`bonkbuild/physics.py`](../bonkbuild/physics.py), pure functions of a few lines each. Air is 1.225 kg/m³, gravity 9.80665 m/s².

## Hover

The least power that can make a thrust T with a disc of area A is `T^1.5 / sqrt(2 ρ A)`. Real motors need more. How much more comes from the maker's bench table: ideal power divided by measured power at each point, interpolated between points. The same efficiency is then used with the propeller of this build.

Full throttle is scaled from the bench test by voltage squared and propeller size to the power 2/3, and never credited above the bench value.

Anything in the wash of a propeller costs thrust: 0.6 of the share of the disc it covers.

## Running time

`pack energy × 0.85 / power`. Packs drained in less than an hour get Peukert's correction with an exponent of 1.05.

## Driving

Torque per motor is `m g (rolling · cos slope + sin slope) · wheel radius / 2`.

## Planes

Cruise is 2.2 times stall speed. Power is `m g v / (lift-to-drag × propulsion efficiency)`. This is the roughest model here.

## Constants we chose

None of these is measured on the machine in front of you. Replace them when you have numbers.

| Constant | Value | Used for |
|---|---|---|
| `USABLE` | 0.85 | Share of a pack that can be used |
| `PEUKERT` | 1.05 | Fast discharge |
| `C_DERATE` | 0.6 | Share of a printed C rating to plan with |
| `REG_EFF` | 0.85 | Onboard 5 V regulator |
| `WIRING_G` | 3 g | Leads, connectors, screws and tape on a palm-size drone |
| `WASH_DRAG` | 0.6 | Parts in the propeller wash, and the ribs of a printed frame |
| `BOARD_G` | 3.5 g | The designed circuit board, when the search looks whether there is room for it |
| `DUCT_WALL_MM` | 3 mm | Duct wall and tip gap, each side |
| `V_LOADED` | LiPo 3.6, LiHV 3.65, Li-ion 3.5, NiMH 1.15 V per cell | Voltage in the middle of a discharge |
| `WING_LIFT_TO_DRAG` | 6 | Small foam twin |
| `WING_PROP_EFF` | 0.40 | Battery to thrust power |
| `ROLLING` | wheels 0.03, tracks 0.12 | Hard indoor floor |
| `GRIP` | 0.6 | Rubber on a clean floor |
| `DRIVE_LOAD_SPEED` | 0.9 | Speed kept under light load |

The plastic strengths behind the printed frame are in [FRAME.md](FRAME.md).

## How it compares

The only comparison so far is with another calculation. In ArduPilot's simulator the example drone with its designed parts draws about 2.5 A in hover; this model says 2.9 A. No measured flight stands behind either.
