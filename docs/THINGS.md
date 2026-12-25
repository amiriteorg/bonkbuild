# Things, and things that don't exist yet

A bookshelf, a wall hook, a wind turbine, a phone. Whatever isn't a drone, a robot we know or a small electronic system is a *thing*: pieces that are printed, sawn from wood, metal or carbon tube, cut by a laser, bought or made as a circuit board, put together.

```sh
bonkbuild build "A bookshelf 80 cm wide and 1.8 m high for heavy books" -o shelf
bonkbuild build "A small wind turbine for my balcony that charges a 12 V battery" --model claude-code -o turbine
```

The first is one of the drawings in [`things/`](../things), with your sizes. The second was drawn by nobody. A language model draws it, and code checks it.

## How something new is drawn

1. **Brief.** The model lists every single thing you asked for, in your words. Code puts back any number it forgot. Then it adds what somebody who knows such things would look at first: for a boat the hull, stability, speed, the propeller, keeping water out.
2. **Research.** It looks those questions up on the web. Each fact comes with a quote, and code opens the page: no quote there, no fact. Where measurements decide something, such as how a rotor performs or what people can feel, code also searches open research papers and gives the model the passages with numbers ([more](#research-papers)). At the same time it finds parts, first in the [parts list](LIBRARY.md), then on the web.
3. **Circuit**, if it has one. Code follows every wire and checks voltages, currents, grounds, signal levels, addresses and the pins of the controller. Mistakes go back.
4. **Drawing.** It weighs up at least two ways to build it, picks one, and draws every piece in a small language of shapes with sizes that depend on each other. Code builds the shapes, weighs them and looks for mistakes. Bought parts that overlap by a millimetre or two it moves itself. The model then sends corrections, only for what changes, up to five times.
5. **Program**, at the same time, if a controller needs one. Code writes the pin numbers from the circuit and compiles it with [PlatformIO](https://platformio.org) if that is installed.
6. **Better sizes.** The model marks the sizes that only engineering decides. Code tries many values, runs every check on each, and keeps what is lighter, cheaper or lasts longer, whichever your words ask for.

What is still wrong is shown as failed. Then there is a drawing, but no file to make it from. A wish of yours that the design doesn't meet counts as failed too. On the page, "Why" shows each wish with what answers it, the ways that were weighed up, and every fact with its page.

Claude Sonnet drew these, and nothing failed in the checks we had at the time: a wheelchair ramp, a game console, a walking robot with four legs, a watch that shows your pulse, a balcony wind turbine, a receipt printer and a metronome for the wrist. The first six took 3 to 14 minutes, before research, circuit and program were steps of their own. The metronome went through all of them in 10 minutes. None has been made.

On 24 December 2026 three came out of a whole run with nothing failed, in 14 to 18 minutes each: a tricopter that films, with a tail motor on a servo and arms that fold back (514 g, about $330), a 57 cm lake boat with a radio link for 1 km (1.5 kg, about $690), and a diving robot on a 25 m cable for 10 m of depth (3.2 kg, about $2,600). All have warnings on their page. The tricopter hovers for 9.8 minutes where its own target was 10, and takes up to 111 of the 116 A its battery gives. It also came with a flight program of its own, which lowered the thrust below what it needs to hover after four minutes. That is why things that hover now get a flight controller you can buy, with Betaflight, INAV or ArduPilot. Drawn again that way, it took 22 minutes and missed two aims that the drawing had set itself: 10 minutes in the air (it reaches 6.8) and no propeller in a wide picture. The boat stays over once it is tipped to 45°, and it has 43 °C in its hull in the sun, 2 °C below its limit. The robot has less than 1 °C to spare inside, and can't move sideways. Nobody has built any of them. An earlier try at the boat failed, because our own check took the hole for its propeller shaft for an open door.

On 25 December two more came out: a six-wheeled cart for 15 kg of firewood (13 kg, about $740, 24 minutes) and a galvanized steel rack for four bicycles (34 kg, about $136, 10 minutes). With the grip we count on grass, which is our own figure, the cart gets up 15.5° where 15° was asked. It has no parking brake, so its page asks for chocks. The rack passed every check, and one was missing: nothing pushed its thin plates sideways, and a leaning bike would have bent them. Code asks for that now. With "Each fin must hold up a bike that leans on it with 15 kg" its plates went from 3 to 6 mm in three minutes, and the rack to 49 kg and $198.

A change in your own words was made with a real model before that, too: "Add a small pin that locks each front arm when it is open." After five minutes the first tricopter had a spring plunger in each arm, with two pieces changed for it and everything else as before.

The page says what is happening, and you can stop it. After 20 minutes it takes the best drawing it has instead of asking for another correction. The same happens when your plan's limit is reached halfway, and the page says so. A drawing like that uses a noticeable part of a plan's limit.

The model never decides whether something works. Weights, prices and links of bought parts come from the list. When the list doesn't have them, the page says "estimate".

## Research papers

`bonkbuild papers "vibrotactile spatial acuity wrist"` shows what open papers say, with the passages that have numbers. It needs no language model. Use the words a researcher would put in a title.

It searches [OpenAlex](https://openalex.org), which knows papers from everywhere, [arXiv](https://arxiv.org), which has the newest on robots, control and flight, and [Europe PMC](https://europepmc.org), which has the whole text of open ones. All are free and need no key, and OpenAlex stops after about 100 searches a day. Code opens the papers whose publishers let programs read them, waits as long as each site asks, and keeps what it read in `~/.bonkbuild/papers`. Of the others it only has the abstract.

When something new is drawn, the model says which words to look for, and gets the passages for up to two and a half minutes of reading. This also works with models that can't search the web. A quote that isn't in the passage is thrown away, but a paper can be about something bigger or faster than your thing. Read it before you rely on it.

## Changing it in your own words

With a thing in view and a language model chosen, the page asks "What should be different?". Say "20 cm longer, and with a light". The model gets the finished drawing and sends back only what changes. Pieces, looks and sizes you didn't mention stay, and so do sizes you set by hand. If the change needs other parts or facts, it looks for those. The circuit and the program are only written again when they have to be. Then everything is checked as before. From the command line: `bonkbuild change FOLDER "20 cm longer" -o NEW`, where `FOLDER` is what `build -o` wrote.

It works for everything on this page, the ready things too. For drones, rovers and modules in a box, change the goal instead.

## Sizes you leave open

"A table 2 m long" doesn't say how high the frame under the top has to be. The usual 90 mm would be too weak for that length, so code takes the nearest height that holds, 115 mm, and says so next to the number. It only does that with sizes that decide nothing but strength, and never with one you set.

Say "the cheapest" or "as light as possible", or pick it under "What you leave open", and code tries those sizes one step at a time with every check on each. A version counts only when no warning is new and none gets worse. No size gets more than a fifth smaller than usual, because no check knows how much a table wobbles. Often the usual sizes are the least already, and then the page says that. This works for tables, benches, stools, shelves, laptop stands and garden beds. Brackets and hooks work out their thickness from the weight anyway.

## What is new says so

If you can't buy it like this, or nobody knows whether it works, the headline is "New. The sums work out, but nobody has built it". It then lists every open question with the cheapest test that settles it, and a plan of prototypes, the riskiest first. It also says what only a factory can make, and what needs approval, such as anything with a radio in it.

## What gets checked

| | |
|---|---|
| Shapes | Every piece is one closed body. No two are in the same place. What touches nothing is pointed out |
| Making | Fits the printer, walls of at least 0.8 mm, no steep overhangs, bridges up to 12 mm. Boards fit on sheets of 2440 × 1220 mm with 4 mm for the saw. Pine up to 250 mm wide comes off boards of 4 m that already have its width and thickness |
| Strength | What carries weight is treated as a beam, held at one end or resting on both |
| Standing | How far you can tilt it before it falls. Whether it stays up with someone at the edge of a table or seat, as [EN 1022](https://cdn.standards.iteh.ai/samples/23919/5cdef10010114beabd0941f0029c1c4d/SIST-EN-1022-2006.pdf) tests chairs: 60 mm in from the edge, with 20 N outward. For tall furniture from 10 kg up, whether a push of [44.5 N at the top](https://www.eurofins.com/toys-hardlines/resources/articles/furniture-testing-101-storage-furniture-stability-testing-for-safer-homes-and-stronger-brands/) tips it, the one a chest of drawers has to take in the USA |
| Legs | Whether thin upright legs bend out to the side and fold (buckle). They are counted as crooked from the start and free to sway, by the curve c of EN 1993-1-1, with everything on two of them |
| Joints | Whether bolts, welds, screws, melted-in inserts and glue carry what goes through them, and whether the wall around a bolt does, with half of it left. Metal and wood by EN 1993-1-8 and EN 1995-1-1, plastic and glue by measurements. The drawing has to say where they are |
| Your numbers | Each becomes a sum: hours from capacity and power, thickness from the layers |
| Circuit | Every input gets a voltage it can take, sources can feed what hangs on them, no two outputs on one wire, one common ground, no address twice, only pins that exist and are free on that board |
| Program | Uses every signal of the circuit, only libraries from known makers, and compiles for that board |
| Boats | See below |
| What flies | See below |
| What drives | See below |
| Warmth | How warm the air and the walls of a closed housing get, in the sun too |

The strengths we count on are our own, low on purpose, and not measured on your material:

| | Weight | Along the layers or the grain | Across printed layers | Stiffness |
|---|---|---|---|---|
| PLA | 1.24 g/cm³ | 15 MPa | 8 MPa | 1400 MPa |
| PETG | 1.27 g/cm³ | 13 MPa | 7 MPa | 1000 MPa |
| Plywood | 0.65 g/cm³ | 10 MPa | 10 MPa | 6000 MPa |
| Pine | 0.5 g/cm³ | 8 MPa | 8 MPa | 8000 MPa |
| Steel | 7.85 g/cm³ | 120 MPa | | 210 000 MPa |
| Aluminium | 2.7 g/cm³ | 60 MPa | | 70 000 MPa |
| Carbon fibre | 1.6 g/cm³ | 100 MPa | | 30 000 MPa |

Plain steel (S235) starts to stay bent at 235 MPa and soft aluminium (6060 T5) at 120 MPa, so half of that is left as reserve. The heat of a weld makes aluminium weaker than that. For its carbon tubes [Easy Composites](https://www.easycomposites.eu) gives 400 to 650 MPa and 28 to 64 GPa along the tube. We count on much less, because such tubes crack where they are squeezed or drilled, and no check sees that. Of 32 tubes, rods and strips in their list, ours come out between right and 12 % too heavy, but for one thin strip whose listed weight can't be true. Bolts and welds are checked where the drawing names them (`joins`), and a metal thing that names none says so. A bolt counts with the thinnest place in its thread. A weld in steel counts with 208 MPa, one in aluminium with 64 MPa, because the heat makes the metal beside it soft (EN 1999-1-1). Those are before we take off half. The sums for bolts match published tables, but nothing was pulled apart to try them. A wood screw has to reach six times its thickness into the second board, and into the end of a board it counts a third and holds no pull. Glue between them isn't counted. Bolts that work loose and joints that tire from shaking aren't checked, and the walls of a very thin tube can dent before the tube bends. Legs that lean aren't checked for folding. A load can also push level, `aside`, like the wet soil in a garden bed, which we count as heavy as water. That bends a board. It doesn't count for tipping over, and what is on the shelves isn't counted either. Rivets aren't checked either.

Screws and glue in plastic have no standard, so they go by what others measured. [SPIROL](https://www.spirol.com/assets/files/inserts-for-3d-printed-assemblies-us.pdf) pulled M6 inserts out of printed PLA (about 4300 N) and PETG (about 3800 N) with 5 walls and 55 % infill, read off its charts. With 2 walls and 15 % infill it was about two thirds, and we count on that: 8 and 7 MPa around the insert. An insert needs 2.4 mm of plastic around it ([Kastner and others, 2023](https://doaj.org/article/70158486ccf74318b3e1a9ad8092b133)). [Pinar and others, 2023](https://doi.org/10.30855/gmbd.0705073) pulled M4 screws out of 27 prints of PLA and got 320 to 2110 N, least with little infill. They don't say how deep the screw went. We took 10 mm from their photo and count on 4 MPa, which is an estimate, and so is PETG, which we found no test of. Epoxy on PLA held 3.2 to 4.2 MPa in tests of lap joints that we only know from a review, so we count on 3.2. Metal glued by hand counts 10 MPa, less than half of what 3M measured on sandblasted aluminium. Wood gives way before its glue does. How much of that is left when something pulls a glued face open is our guess.

Samples in open papers broke at much more:

| | Broke at | We allow | Paper |
|---|---|---|---|
| PLA, printed flat | 55 MPa | 15 MPa | [ems.881254](https://doi.org/10.26701/ems.881254) |
| PLA, printed upright | 36 MPa | 8 MPa | the same |
| Pine | 41 to 71 MPa | 8 MPa | [f16020265](https://doi.org/10.3390/f16020265) |
| Plywood | 64 MPa | 10 MPa | [polym12081796](https://doi.org/10.3390/polym12081796) |

The room between is for bad prints, knots, sharp corners and time. Time matters most for plastic: it slowly stretches under a weight that stays. Papers don't agree how fast. In [one](https://doi.org/10.3390/polym12122962) printed PLA broke within about two hours at 15 MPa, though its numbers look odd to us. In [another](https://doi.org/10.5545/sv-jme.2022.191) it held 20 MPa for three hours at 40 °C and failed fast at 60 °C. So printed parts get a warning above two thirds of what we allow, and PLA isn't for a hot car. For PETG we found no good measurement of upright prints.

A weight on one spot of a wide board, such as a table top, bends more of it than the strip right under the weight. We count 100 mm plus 0.6 times the way between the rails, a rule from concrete slabs. Nobody has tried it on plywood here.

A beam is a simple picture. It doesn't see where stress gathers in a corner, how screws pull out, vibration, heat, wind that changes, or years of use. Don't trust it with a person's weight without a careful test.

### Boats

Code puts the drawn hull into water, slice by slice, until it pushes away as much as everything weighs. From that come:

- how deep it sits and how much stays above the water,
- whether it stays upright: how far its weight is below the point it swings around, and how far it can be tipped before it stops coming back. A boat that has to right itself gets that as a goal, and a drawing whose words say it does when the sum says no is sent back,
- whether it floats level,
- the drag at its speed: friction by the ITTC 1957 line, waves by a curve fitted to 1018 towing tank measurements of 70 yacht hulls ([Caprace](https://doi.org/10.17632/gw23dgzn6h.4), CC BY 4.0). On hulls left out of the fit, nine of ten results were between 24 % too low and 20 % too high, and the worst was half of what was measured. Those hulls are smooth and pointed. A box needs more. Above a Froude number of 0.8 the curve rests on two hulls.

Water gets into a hollow through any opening wider than 12 mm that is under water. Smaller ones count as sealed around a shaft or a cable.

For what dives, all of it goes under. Then it says how much it rises or sinks, whether its lift sits above its weight, how level it hangs, and how hard the water presses. What a thruster or a lamp weighs under water has to come from its data sheet. Without it, the page says so.

For a plain box these agree with the sums on paper, which a test compares. Wind, waves, planing, the drag of rudder and shaft, and water that gets in through a seal are not in it.

### Walls under water

A tube under water caves in long before its material breaks. How early depends on how long, wide and thin it is. Code finds the largest dry room of the hull and works out what its walls, domes and lids hold, with the sums of [Kirkland and Bett](https://www.osti.gov/servlets/purl/1897867) from Oak Ridge, who compared them with more than 500 tests. We ask for 2.5 times the depth, and below 1.5 times it counts as failed.

We compared our code with 87 tubes of steel and brass that [A. P. Carman](https://archive.org/details/collapseofshortt00carmrich) crushed in 1917. It said 4 % too much for the one in the middle, and for eight of ten it was between 24 % too little and 39 % too much. The worst was 90 % too much, for a very thin tube. Three tubes [printed from resin](https://doi.org/10.24294/jpse.v7i1.4070) held 8 to 53 % more than we work out. No printed tube with visible layers, such as yours, was among them.

Printed walls count as solid, so print them with 100 % infill. For a part you buy, the depth its maker states counts, and the page says if there is none. Seals, joints, holes, scratches and months under water aren't in it, so lower it empty first.

### Things that fly

A drawing names its propellers, with the motors that turn them, and its wings. Lying flat a propeller lifts, standing across the flight it pushes forward.

For propellers code works out the thrust at full power, the power to hover, whether the weight hangs in the middle of them, whether two overlap, and how many amps the motor takes. For wings it cuts through what is drawn and reads area, span and profile. From that come the slowest speed, the point the weight has to be in front of, the drag, the climb and the power to fly level.

How far that can be trusted:

| | Measured by | What we work out |
|---|---|---|
| Thrust and power of propellers, 4 to 21 in | [UIUC Propeller Database](https://m-selig.ae.illinois.edu/props/propDB.html), about 23 000 points in a wind tunnel. Our curves are fitted to them | nine of ten within about 25 % |
| How fast a propeller turns for its thrust, 12 to 26 in | T-Motor's test bench, 282 points that nothing was fitted to | nine of ten between 5 % too slow and 8 % too fast |
| The same for 4.5 to 11 in on small fast motors | [T-Motor's bench for small drones](https://www.ligpower.com), 555 points that nothing was fitted to | nine of ten between 9 % too slow and 15 % too fast |
| Power for a given thrust, motor and propeller | [T-Motor](https://store.tmotor.com), 59 motors on their bench. Not used for the curves | nine of ten between 14 % too low and 19 % too high |
| The same for small fast motors | the 555 points. Three blades got 20 % on top because of them | nine of ten between 31 % too low and 35 % too high |
| Thrust at full power | both benches, 416 tests with propellers from 4.5 in. One factor is fitted to them | eight of ten between 11 % too low and 32 % too high |
| Power to fly level | [a flying wing of 60 cm in a wind tunnel](https://doi.org/10.3390/en19081892), at three weights | the real one needed 0.7 to 1.15 times our sum |

That last line holds from 1.4 times the slowest speed on. Closer to it the real plane needed up to three times as much, so the page warns there. That a small wing carries a lift coefficient of 1.0 with a profile and 0.7 without is our own figure, on the careful side. Drag along the skin (0.010) comes from two small planes: that one, and [another in free flight](https://hal-enac.archives-ouvertes.fr/hal-01333870).

Not in it: how it steers, spins and lands, whether its tail and fin keep it straight, flutter, gusts, what a body under the propellers costs, propellers above each other, helicopters, balloons and flapping wings. Try it low, over grass, and look up what the law allows where you live.

### A drone for a load

"A drone that carries 2 kg for 20 minutes" isn't one drawing that gets stretched. [`lift.py`](../bonkbuild/things/lift.py) goes through the parts list each time: 30 motors with the propellers their maker tested them with (94 pairs), 212 batteries and 10 carbon tubes. It takes the cheapest set that lifts the load, lasts that long and has at least twice the thrust it weighs, which is [what ArduPilot asks for](https://ardupilot.org/copter/docs/advanced-multicopter-design.html). Then it draws the frame around them: arms, clamps, plates, legs as long as the load is high, a mast for the GPS. You get the saw list, the plates, the prints, the wiring and the settings for ArduPilot.

- Power to hover follows the maker's own measurements, with 4 % on top for the arms in the wind of the propellers. That 4 % is our figure.
- Flight time is hovering with the load until 15 % of the battery is left. Flying fast, wind and cold take more.
- What the battery gives for longer than a moment also limits the thrust. Where a seller only prints a C rating, we count 60 % of it.
- The arms may carry 60 MPa and give 1.2 % of their length at full thrust. The seller of the tubes says 650 MPa.
- No propeller is perfectly balanced, so it pulls at its arm once a turn. An arm that swings by itself just as fast shakes itself loose. [A test at KU Leuven](https://past.isma-isaac.be/downloads/isma2016/papers/isma2016_0797.pdf) shows that pull with a 10 inch propeller at 86 turns a second: about 60 times stronger than the one at twice that speed, read off their chart. So we work out how fast each arm swings and how fast its propeller turns in hover, with the load and without, and pick tubes and clamps where the two are at least about a fifth apart. The turns are the maker's own measurements. That clamps and plates make an arm up to 15 % slower is our guess. Nobody has tapped one of these arms and measured it.
- It stops near 5 kg for a few minutes, 3 kg for ten minutes, or 2 kg for 40 minutes, because one board controls all four motors and takes 6 cells and 45 A each.

Nobody has built one of these yet. The holes for the motor's screws are missing in the plates, because T-Motor shows them only in pictures. What a hard landing does isn't worked out, and neither is how arms, legs and load swing together.

### A drone to fly through goggles

"A 5 inch FPV drone" works the same way. [`fpv.py`](../bonkbuild/things/fpv.py) goes through the motors that T-Motor tested with a propeller somebody in the parts list sells, and through the batteries. It takes the cheapest set that has the thrust and the time you ask for: 5 times its weight and 6 minutes of hovering if you say nothing, 8 times for racing, 7 inch propellers and 15 minutes for long range. The main plate with its four arms is drawn for that set, just long enough that no propeller comes near another one or the battery. You get the plates to have milled, the holder for the camera to print, the wiring and settings for ArduPilot.

- Hovering time follows the maker's own measurements, with 8 W for the video. DJI doesn't say how much it takes, so that is a guess.
- Arms may carry 100 MPa and give 3 % of their length at full thrust. None is thinner than 5 mm, because a crash isn't worked out.
- As with the drone for a load, no arm may swing by itself about as fast as its propeller turns in hover. Carbon plate differs a lot, so this has to hold from 30 to 60 GPa.
- The holes for the motors are 16 × 16 mm, and 19 × 19 mm above 25 mm of stator, as in iFlight's list. T-Motor shows them only in pictures. Measure your motor before you order the plate.
- Below 5 inch and at 6 inch nobody in the list both tests a motor and sells its propeller. For smaller ones you get a kit with guards.

Nobody has built one of these yet either. What flying fast takes isn't worked out, and prices in euros are counted as dollars.

### Things that drive

A drawing names what it stands on, which of those wheels have a motor, how fast and how steep it has to go, and the worst floor. Code reads the size and the place of each wheel from what is drawn, shares the weight between them, and works out the speed at full power, how much of their strength the motors need on the flat, the steepest slope and what stops it there (motors, grip or tipping over backwards), the force to turn on the spot, the room under it, and the power from the battery. A motor from the parts list brings its own numbers, turned into the voltage it gets.

| | Measured by | What we work out |
|---|---|---|
| Speed of a gearmotor under load | [Pololu](https://www.pololu.com), 202 gearmotors | nine of ten within 6 % |
| Its current under load | the same | nine of ten between right and 26 % too high |
| Rolling on hard floors: 1.5 % of the weight | [solid rubber wheels of 125 mm](https://doi.org/10.1142/S1758825121501167): 0.9 to 1.4 %. [Wheelchair wheels](https://www.resna.org/sites/default/files/conference/2018/wheelchair_seating/Dickey.html): 0.8 and 1.5 % | |
| On carpet 4.5 %, on firm earth 5 %, for a wheel of 125 mm | the same wheelchair wheels of about 60 cm: up to 2 and 2.3 %. A small wheel sinks in deeper, so we count one over the root of its size | |

| On grass 16 % for a wheel of 125 mm, 7.6 % for one of 550 mm | [tires of ATVs on a pasture](https://doi.org/10.1017/dsd.2020.75), 467 to 655 mm: 4.9 to 9 % in short grass, 7.3 % in the middle. That smaller wheels need more follows the same root | |

What it carries counts in all of that, when the drawing says how many kilograms lie on which piece. A design can bring its own figures for grip and rolling from a source, and then those count.

Gravel (10 %) and sand (25 %), how well rubber grips, and that a motor can do a quarter of what stops it for hours and half of it on a slope are our own figures. Wet leaves and mud aren't in it. Neither are kerbs, holes, braking, how it behaves in a fast curve, and whether it finds its way.

### Warmth in a housing

A drawing says which pieces close the housing, how many watts turn into heat inside, how warm the day is and whether it stands in the sun. Code takes the outside of what is drawn and works out how warm the air inside gets, and whether the walls go soft: 50 °C is our limit for PLA, 65 °C for PETG.

| | Measured by | What we work out |
|---|---|---|
| How warm the outside of a small box gets | [a black copper box of 42 × 42 × 15 mm](https://biblio.ugent.be/publication/1999372) with 1 to 8 W in still air. Our formula is theirs, fitted to it | within 5 % |
| How much heat a plastic cabinet loses | [makers of cabinets](https://cdn.automationdirect.com/static/specs/enclheatingselection.pdf) count with 3.5 W for each m² and degree | 3.3 to 3.6 |

From the air inside to the wall we use the same formula, and nobody measured that for a small printed case here. The sun counts with 800 W/m² on the top, and what a color takes of it is our own figure. Not in it: hot spots, so a chip is warmer than the air around it, wind, fans, and what openings bring.

## What moves

A drawing says what turns or slides, around which shaft and how far: a lid, a rudder, gears, a leg. Several joints can move at once, and one can carry another. Cranks and steps are written as sums. Code puts everything in up to 72 places along the way, so that nothing moves more than about 4 mm between two of them where that is enough, and compares the pieces in each. It names the first two that get in each other's way. Something thin that goes by fast can slip through, so the check says how far apart its places were. Each move is looked at by itself, not together with the others.

Where the drawing says what a motor gives at its joint, code compares that with what holding the pieces there takes, at the worst place, plus the load the drawing names. Below that it fails, and below one and a half times as much it warns. Speed, friction and shocks aren't in it.

On the page you can move it with a slider or let it play. The ready hinge and the gears do it too.

## Files

`report.md`, `drawing.svg` with all sizes, `shopping.csv`, one `.stl` for each printed piece, one `.dxf` for each board or metal plate with a cutting plan, `sawing.csv` with the lengths to saw off each bar of tube, `.kicad_pcb` with the outline of each circuit board, and `thing.json`, which is the drawing itself. With electronics also `circuit.svg`, `circuit.kicad_sch` for KiCad, `wiring.csv`, and `firmware/`, which PlatformIO opens.

`thing.step` has every piece in its place as a CAD solid. Round is round there, so a workshop can measure it and a CAD program can change it. It is drawn a second time, with build123d, and each piece is compared with the mesh that was checked: its volume within 2 % and its size within 0.3 mm. What twists, lofts and free hulls make comes with flat faces, and the page names those pieces. It needs `pip install -e ".[design]"`, so the hosted page doesn't make it.

`hub_board/` is a circuit board for KiCad that joins the parts, with its copper laid. Each part gets a plug (JST XH) with its pin names beside it, and resistors are soldered on. What draws more than a plug carries (3 A) stays a thick wire, and `README.md` in that folder lists those, with the fuses for thin wires. It also says whether the drawing has room for the board. The checks: every contact against the circuit, every net in one piece, and the distances. KiCad's own rules find nothing on the two boards our tests give it. Yours should go through them too. Nobody has made one. It needs `pip install -e ".[design]"`, and the hosted page doesn't make it.

The board files of the drawing itself hold only the outline. The schematic has no footprints, because which one fits depends on the part you buy. The firmware was compiled at most. It has never run.

## What does the work

Shapes are built with [Manifold](https://github.com/elalish/manifold) (Apache-2.0), in Python and in the browser alike. A test compares the two. Boards are written for [KiCad](https://www.kicad.org).

## The phone

One of the ready drawings is a phone you could put together today, from a Raspberry Pi Compute Module 5, a 4G card and a DSI screen. It is thicker than one from a shop, and the page says why. Where its numbers are from:

- Computer: [CM5 product brief](https://datasheets.raspberrypi.com/cm5/cm5-product-brief.pdf), [data sheet](https://datasheets.raspberrypi.com/cm5/cm5-datasheet.pdf)
- 4G: [EG25-G on a mini PCIe card](https://www.waveshare.com/eg25-g-mpcie.htm)
- Screen: [6.25 inch DSI LCD](https://www.waveshare.com/6.25inch-dsi-lcd-b.htm)
- Camera: [Camera Module 3](https://www.raspberrypi.com/products/camera-module-3/)
- Battery: [5000 mAh LiPo](https://www.electrokit.com/en/battery-lipo-3.7v-5000mah-jst-ph)
- Radio rules: FCC 47 CFR 2.803 and 15.23 in the US, 2014/53/EU in the EU
