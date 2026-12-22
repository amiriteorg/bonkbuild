# The 3D models

Every part is drawn in Python, in [`bonkbuild/looks`](../bonkbuild/looks). The page shows the drawings with three.js, and `bonkbuild design` writes the same drawings as a STEP assembly. `machine.glb` on the page is for Blender and other viewers.

The tests compare each board and battery with the box the fit check uses for it. The two may differ by 3 mm at most, for plugs and pins that stick out.

## Where shapes come from

Point at a part on the page and it says so.

| | Parts |
|---|---|
| The maker's drawing or CAD file | Pololu's boards, motors, Romi and Zumo, the Raspberry Pi Pico 2 W |
| An open 3D model | SO-101 arm, X500 frame, Crazyflie 2 |
| Size from the maker, details from photos | MicoAir, Seeed, Adafruit and Slamtec boards, propellers, the T1 Ranger |
| Only the size from the maker | whoop frames, the 1S flight boards, the SpeedyBee wing board, GPS, receiver |
| Our own layout | the circuit board, canopy, bracket and printed frame |

Pololu's CAD files were measured, not copied. Maker logos are left off.

## Models by others

Reduced to fewer triangles by [`scripts/build_meshes.py`](../scripts/build_meshes.py), which pins every source file by commit and checksum. The licences lie next to the models in [`web/models`](../web/models).

| Model | By | License |
|---|---|---|
| [SO-101](https://github.com/TheRobotStudio/SO-ARM100) | The Robot Studio and Hugging Face | Apache-2.0 |
| [X500](https://github.com/PX4/PX4-gazebo-models) | Rudis Laboratories | BSD-3-Clause |
| [Crazyflie 2](https://github.com/google-deepmind/mujoco_menagerie) | W. Hönig, in MuJoCo Menagerie | MIT |

## Drawing a part

Add a function to `parts.py` and a line to `LOOKS`: the function, where the shape comes from, and the board's width and height. A part without one shows up as a plain board of the right size.
