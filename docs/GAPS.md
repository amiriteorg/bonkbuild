# Gaps

What Bonkbuild doesn't know, doesn't check or can't do yet. Remove a line when it is closed.

## Nothing has met the real world

- No machine, board, canopy, bracket or frame from here has been built. The first person to build one is the first real test.
- The receiver's pad order and the direction of the SH and XH cables come from drawings and photos. They are the first bench tests for that reason.
- Whether the bracket's screw heads clear the battery cells under the Romi's cover is a bench test too.
- Rover motor and encoder directions can be reversed by how the plugs are wired. `local.h` flips them.
- What a rover carries is our guess: three times its own weight at most. The maker of the two chassis gives no number.

## Parts

- The database is small: about 160 parts for drones, rovers, planes, arms and small systems. "Best" means best of those.
- Some shops block automated reading. Those numbers were read through a search engine and say so. `bonkbuild parts verify` can't check them and counts them as skipped.
- Prices and stock are from the day in each file. Shipping, tax, chargers and tools are not included, and neither is having the board made.

## 3D models

- Where a maker publishes no drawing, small details come from photos or are typical for such a part. Point at a part on the page to see which. Don't take a hole position from the 3D view without measuring it.
- Cables follow the wiring list, but their paths are drawn, not simulated.
- The STEP file leaves out printed words, and the open models of the arm, the X500 and the Crazyflie. Their makers publish better CAD.

## Build order

- The steps come from the parts list and the wiring, not from anyone's workbench. Nobody has followed them yet.

## Reading a goal

- Bonkbuild's own reader goes by words, not by meaning. It lists the words it didn't use, so check that line. A word it knows can still be meant differently.
- Bonkbuild's own reader can't draw anything new. For boats, walking robots, mowers, helicopters, drones with three or six motors, flying wings and whatever else isn't in [`things/`](../things) it says so and points to a language model, which runs on your own computer only.
- Rovers drive where they are told. They don't follow lines or avoid obstacles by themselves, and drones don't follow people or send live video.

## Things

- None of them has been made. The sums are simple ones, with strengths we chose ([THINGS.md](THINGS.md)).
- For what a model draws new, only what can be calculated is checked: shapes, weight, printing, simple strength, standing, and the sums the model wrote for your numbers. Whether those are the right sums isn't. Read the "why" under each.
- Metal is checked as a beam like wood. Thin upright legs are checked for folding, as one long bar without braces. Bolts, welds and wood screws are checked by the sums of the building standards, where the drawing names them. What leans against a plate counts only when the drawing says so. Code asks the model about thin upright plates once. Rivets, legs that lean, walls thin enough to dent, and metal that tires from shaking are not. Its prices are rough figures of ours.
- "Touch nothing" is a warning, not a mistake, so look at what holds each piece.
- The circuit of something new is checked wire by wire, but only against what the model wrote about each pin. Where code didn't find the pin names on the maker's page, the page says so. Noise, inrush current and antennas aren't checked.
- Its firmware was compiled at most, never run. The board that joins its parts takes ready modules by cable. It isn't one small board with bare chips on it, as a product from a shop has.
- Papers are found by words, so a good one with other words is missed. No language model has used them for a drawing yet.
- A fact counts when its quote is on its page. That doesn't make the page right, or the fact the one that matters.
- "Better sizes" only looks at sizes the model marked, for a minute and a half, and finds a good spot, not the best one. It is as good as the checks are.
- The drag of a boat is fitted to yacht hulls. Blunt hulls, wind, waves and planing aren't in it. For what dives, walls are checked against the pressure ([THINGS.md](THINGS.md#walls-under-water)), seals and joints aren't. The sums weren't compared with tubes printed layer by layer.
- Things that fly: thrust, power, balance, slowest speed and climb are worked out and compared with what others measured ([THINGS.md](THINGS.md#things-that-fly)). Steering, spins, flutter, gusts and landing aren't. A tricopter is the only one a language model has drawn so far.
- Drones for a load have four motors and one board. More than about 5 kg needs 12 cells and separate motor controllers, and loads that must not fall need eight motors. Neither can be drawn yet. Distance is counted at 10 m/s in still air.
- FPV drones come with 5, 7 or 8 inch propellers, one board and no GPS. Speed, crashes and the pattern of the motor holes aren't worked out ([THINGS.md](THINGS.md#a-drone-to-fly-through-goggles)).
- Things that drive: speed, slope, power and turning are worked out from the drawn wheels ([THINGS.md](THINGS.md#things-that-drive)). No whole robot was measured against it, only motors and wheels one by one. How well a tread grips on wet grass isn't known, and we found no paper that measured it. A six-wheeled cart is the only one a language model has drawn so far.
- Warmth in a closed housing is worked out as one average for its air and its walls ([THINGS.md](THINGS.md#warmth-in-a-housing)). Hot spots, fans and openings aren't, and it rests on the watts the drawing names.
- Nothing is checked for vibration, wear or loose screws, except the arms of the two drones that code draws, against the turning of their own propellers. Moving parts are only checked for the moves the drawing names, one at a time.
- Drawn live with Claude Sonnet: a ramp, a game console, a walking robot, a watch, a wind turbine, a receipt printer and a metronome for the wrist. A lake boat, a diving robot, a tricopter, a six-wheeled cart and a steel bicycle rack came out of whole runs with nothing failed, but with warnings. No other model has drawn one here.
- Changing a drawing in your own words has been done twice with a real model, both times for a small change ([THINGS.md](THINGS.md)).
- It turns down some goals. Which ones is the model's decision, by a rule in its prompt.

## The parts list

- What a source leaves out is missing, and what it gets wrong is wrong. [LIBRARY.md](LIBRARY.md) names the gaps.
- A part found on the web is proven to be on the page, not to be good, in stock or sent to where you live.

## Systems

- No memory cards, saved photos or films, recorded sound, Bluetooth sound or recognizing what a camera sees. The page names what is missing in the headline. A part of your own can stand in, but we only check its power, its pin and its place in the case, and only simple on/off, dimming and voltage signals get firmware.
- Mains voltage is refused, always. Batteries are single lithium cells of up to 6600 mAh, so strong motors need a plug.
- One controller, one servo board, so 16 servos at most. No circuit board, no motor synchronization, and nothing that needs fast control such as balancing or CNC paths.
- The camera's picture goes to Home Assistant. Its own web page has no password, so it is in the firmware but switched off.
- It wakes to one fixed phrase, "okay nabu". It doesn't understand sentences.
- Carbon monoxide, gas and pH sensors need calibration, and none of this replaces a certified alarm.
- Solar: we size the panel for one hour of full sun a day, our figure for a gray winter day. It isn't looked up for your place.
- What a motor lifts is checked as weight times distance, with half again to spare. Speed, springs, wind and jams aren't. We count on 15 MPa between printed layers in its bracket, and that is our figure.
- For four of the five servos the bracket's holes are typical, not from that servo's own drawing. Only the FS5103R's are. Hold the servo against the bracket's file before you print.
- The frame, belts and couplings around a motor are yours.
- The generated firmware passes `esphome config`, and samples were compiled for the real chip. None has run on one. One generated rule (dry soil, pump) has run on a computer, with a stand-in sensor and pump. The tests here only check its structure, because ESPHome isn't installed with them.
- The case is sized from the makers' outer dimensions. Parts sit in shallow corners without screws of their own. It isn't waterproof.
- Battery life counts the sleep current of the controller and the parts, not the aging or the cold. How often a day something happens is our guess, and the running time says which: 20 times for a door or a motion sensor, 6 for a pump.
- On a battery it sleeps until a door or a motion sensor wakes it, if that is the only thing it waits for. Buttons, keypads, screens, two conditions in one rule and anything you switch yourself keep it awake, and then it lasts days. That a door wakes a sleeping board hasn't been tried on one, so test that first.
- The LoRa radio sends plain packets without encryption, and the receiver isn't part of the machine.
- A rule has up to four conditions, all of which must be true, and one action. There is no "or" except a second rule, and nothing learns. A time of day needs Wi-Fi once after every power cut.

## Design step

- Two families only (see the README). Arms, planes and ready-made drones get no board and no printed part.
- The router handles small two-layer wiring boards. It knows nothing about impedance, high-speed signals or power converters.
- Boards are checked by rules, not by a circuit simulation. Heat in the board isn't calculated, only track width.
- Printed parts are checked for shape, clearance, clip strain and overhang. Only the drone frame gets a stress analysis, with plastic strengths we assumed and layers that bond perfectly. [FRAME.md](FRAME.md) has the numbers.
- Printed frames exist for drones only, for three motor and propeller pairs and boards with holes 25.5 mm apart.
- A drone chosen with little time to spare can lose its canopy: the design step leaves it out when its weight would break the goal, and says so.
- A picture gives colors. Shapes need words or a language model, and even then they choose between three forms and four kinds of vents.

## Software

- The drone flies ArduPilot's simulator with a simulated flow sensor, because the simulator has no stand-in for the real one's protocol. Radio, compass wiring and motor order on the real board stay bench tests.
- The rover's control code is the same file on the Pico and in the simulation. Wi-Fi, pin setup and interrupt timing are only compiled, never run.
- The rover listens for commands on the local network without a password. Use it on a network you trust.
- The four language model agents ran against two live models. Claude Sonnet, through Claude Code, read about 15 goals, wrote explanations and looked at a picture. What it got wrong is now caught by code: two rules that pull one motor both ways, and a running time it left out. That is a small sample, so read what it understood. qwen3:8b on Ollama read about 25 goals and slips much more often.
- Codex has only been tried up to its usage limit, plus a stand-in for OpenAI's server, so no ChatGPT model has read a goal here. DeepSeek's server was reached with a made-up key and refused it. The other keys are untested.
- Codex always sends its own `AGENTS.md` from your home folder along. It goes to your own OpenAI account.

## Bonk

- `bonkbuild fly` brings its own hover controller. The one built into Bonk assumes the size, spin directions and 2.5 N rotors of Bonk's demo drone.

## The page

- Tested in Chrome, and by hand in the engines of Firefox and Safari through Playwright. Not in Safari itself, and not on a real phone.
- The hosted page can't run the design step, since that needs KiCad and other programs. It shows one design that was finished ahead of time.
- The prices of the board and the printed parts from the design step aren't in the total.
- The local server forgets its list of designs when it stops. The folders stay, and `bonkbuild qa` works on them.
