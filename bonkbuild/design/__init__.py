"""The second half: once the parts are chosen, design what no shop sells, and prove it.

direction.py  words, a reference picture and a mark become a small set of design choices
shape.py      printed parts as real CAD solids (build123d)
guard.py      the printed drone frame as a solid, and whether it is stiff and strong enough (gmsh, scikit-fem)
board.py      the circuit board that replaces the loose wires
kicad.py      that board as a KiCad project, KiCad's verdict on it, and the factory files
slicer.py     whether a slicer accepts the printed part
firmware.py   rover firmware, compiled and driven against the physics engine
sitl.py       ArduPilot itself, flying this machine with the settings file we wrote
stage.py      runs all of it in order and feeds the new weight back into the machine
qa.py         the record: which tool passed what, which bench tests are left, and who signed
"""
