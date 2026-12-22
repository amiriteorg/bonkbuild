# Physics

The code is [`bonkbuild/physics.py`](../bonkbuild/physics.py), pure functions of a few lines each. Air is 1.225 kg/m³, gravity 9.80665 m/s².

## Hover

The least power that can make a thrust T with a disc of area A is `T^1.5 / sqrt(2 ρ A)`. Real motors need more. How much more comes from the maker's bench table: ideal power divided by measured power at each point, interpolated between points. The same efficiency is then used with the propeller of this build.

Where the points are matters. A drone hovers at about a sixth of full thrust, and a small motor is much less efficient there: BETAFPV's table for the LAVA 1102 14000KV gives 31 % at full throttle and 18 % at 20 g. Until 22 December 2026 this model only knew the peak of that motor and promised flight times up to 60 % too long. When a maker prints nothing but the peak, efficiency now falls to `PART_LOAD` of it towards zero thrust, and the check "Motor efficiency in hover" says so.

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
| `PART_LOAD` | 0.85 | Efficiency left at low throttle when only the peak is published. It fits the 1S flight below |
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

Two whoops other people timed, with the same motors and packs. `tests/test_physics.py` holds the model to both.

| Drone | Timed | This model |
|---|---|---|
| BETAFPV Pavo Femto, 84 g, 2S 550 mAh, 40 mm props | 4:45 ([Oscar Liang](https://oscarliang.com/betafpv-pavo-femto/)) | 4:10 with 7 W for its video unit |
| BETAFPV Meteor75 Pro, 45 g, 1S 550 mAh, 45 mm props | 6:40 in steady hover | 6:36 |

The 7 W in the first row is our allowance. Nobody has flown a machine from here.
