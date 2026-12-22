# Outside programs

All are optional. A check whose program is missing is recorded as "not run", never as passed.

| Program | Checks | Found through |
|---|---|---|
| [KiCad](https://www.kicad.org/download/) 10 | Electrical rules, design rules, layout against schematic. Also draws the factory files | `kicad-cli` on the PATH, the usual install folders, or `BONKBUILD_KICAD` |
| [PrusaSlicer](https://www.prusa3d.com/prusaslicer/) 2.9 | The printed part slices without warnings | the usual install folders or `BONKBUILD_SLICER` |
| [Gmsh](https://gmsh.info) and [scikit-fem](https://github.com/kinnala/scikit-fem) | A printed drone frame is stiff and strong enough | `pip install "bonkbuild[strength]"` |
| [ArduPilot SITL](https://ardupilot.org/dev/docs/sitl-simulator-software-in-the-loop.html) Copter 4.7.3 | The drone takes off, holds its place and lands with our settings | `arducopter` on the PATH or `BONKBUILD_ARDUCOPTER` |
| [PlatformIO](https://platformio.org) | The rover firmware compiles for the Pico 2 W | `pip install platformio` |
| [MuJoCo](https://mujoco.org) and a C++ compiler | The rover's control code drives the simulated rover | `pip install mujoco` |

The variables hold the full path of the program, for example
`export BONKBUILD_KICAD=/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli`.

## ArduPilot's simulator

```sh
pip install "bonkbuild[sim]"
git clone --recurse-submodules -b Copter-4.7.3 https://github.com/ArduPilot/ardupilot
cd ardupilot
./waf configure --board sitl
./waf copter
export BONKBUILD_ARDUCOPTER=$PWD/build/sitl/bin/arducopter
```

On recent macOS the program can fail to start after linking. Building it this way helped on macOS 27:

```sh
LDFLAGS="-Wl,-no_fixup_chains" ./waf configure --board sitl
```

## PlatformIO

The first compile downloads the Pico toolchain, which took about three minutes here. The test for it runs only with `BONKBUILD_PIO=1`.

## Gmsh

On a bare Linux it also needs `libglu1-mesa` and a few X11 libraries. Gmsh has a copyleft license. Bonkbuild only calls it and doesn't ship it.

## Versions used

The designs were checked with KiCad 10.0.9, PrusaSlicer 2.9.8, Gmsh 5.0.0, scikit-fem 12.0.2, ArduPilot Copter 4.7.3 and MuJoCo on macOS. Bambu Studio 2.3.0's command line crashed on that system, so it isn't supported.
