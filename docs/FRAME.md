# The printed guard frame

Shops sell guard frames in a few sizes, and most carry one maker's motors. When none of them meets a request, or when you say you have a 3D printer, Bonkbuild works out its own and compares it with the ones you can buy.

![A drone on a printed 45 mm frame](frame.png)

**Nobody has printed or flown one yet.** Everything below is calculation and simulation.

## How it is chosen

The propeller and motor set the size. Nine shapes compete with the bought frames in the same search: three pairs of propeller size and motor mount, each with hoops 0, 3 or 6 mm further apart. Wider hoops let more air past the board and battery and cost size and weight.

What it is made of:

- Four hoops with 1.0 mm walls, 1.7 mm away from the blade tips. Diamond windows save weight and print without support.
- Three ribs under each motor.
- Four posts for a board with holes 25.5 mm apart.
- A flat floor with two slots for the battery strap and a pad for the flow sensor.

The code is [`bonkbuild/frame.py`](../bonkbuild/frame.py) for the numbers and [`bonkbuild/design/guard.py`](../bonkbuild/design/guard.py) for the solid.

## What `bonkbuild design` checks

| Check | With | Passes when |
|---|---|---|
| One closed solid, clear of every part | build123d | nothing overlaps |
| Weight | build123d | within 6 % of what the search counted on |
| Prints without support | our own overhang check, then PrusaSlicer | no warnings |
| Stiffness | gmsh and scikit-fem | it first bends above 80 Hz |
| Full thrust | the same | stress stays under 5 MPa in PETG |
| A bump | the same | a hoop takes 1 m/s straight into a wall |
| Flight | ArduPilot's simulator | it takes off, holds its place and lands |

The 45 mm frame for ten swarm drones weighs 16.9 g, first bends at 104 Hz, sees 1.5 MPa at full thrust and starts to crack at 1.2 m/s. That last number has little margin. Expect to break some hoops, and print spares.

## Numbers we assumed

None is measured on a print.

| | PETG | |
|---|---|---|
| Stiffness | 1700 MPa | lower than the solid plastic, because it is printed |
| Strength along the layers | 30 MPa | |
| Strength across the layers | half of that | thrust pulls this way |
| Safety factor for thrust | 3 | vibration, motor heat, a bad print |

The stress model agrees with the textbook formulas for a plain beam within 3 %. Finer meshes change the results for a 40 mm frame by about 10 %. It treats the plastic as the same in every direction, so it says nothing about layers that didn't bond. It covers one slow bump into one hoop, not a fall to the floor, and not fatigue.

## Printing it

PETG, 0.2 mm layers, 0.4 mm nozzle, flat side down, no supports. About two hours and 17 g. Then do the first three bench tests in `QA.md`: weigh it, press on each hoop, and make sure no motor screw touches a winding.
