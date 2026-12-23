# The parts list

Motors, servos, ESCs, motor controllers, encoders, batteries, chargers, sensors, displays, chips, connectors, screws, nuts, inserts, bearings, propellers, wheels and gears: what they do, how big and heavy they are, what they cost and which page says so.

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
| `tmotor` | Brushless motors, ESCs and propellers for larger drones, from the specification tables of [T-Motor](https://store.tmotor.com) | every month |
| `bonkbuild` | The parts in [`parts_db`](../parts_db). Each number has a quote | when we change it |
| `yours` | What was found on the web for you. It stays on your computer, in `~/.bonkbuild/library` | when you ask |

We take facts: a number, its unit, its name and the link. Not descriptions and not pictures.

Every reader follows a site's `robots.txt`, waits between pages, says what it is, and stops when a site tells it to. That is why some shops are missing. Adafruit's rules exclude its product list, and Holybro, BetaFPV, mjbots, ServoDatabase, RobotShop and HobbyKing turned our reader away. Parts from there can still come in one at a time, see below.

## How it stays new

A job on GitHub ([`library.yml`](../.github/workflows/library.yml)) runs every Monday, reads what is due and puts the new lists on the branch [`library`](https://github.com/amiriteorg/bonkbuild/tree/library). It never writes to `main`. If a source can't be read, or suddenly has under 70 % of its parts, the old list stays and the run turns red.

bonk.codes reads the lists from that branch. `bonkbuild serve` fetches them when yours are older than a week. `BONKBUILD_OFFLINE=1` turns that off, and `bonkbuild library update` does it by hand.

To read the sources yourself: `bonkbuild library update --read apc dynamixel`. All of them take hours.

## What isn't in the list

`bonkbuild library add "…"`, the button "Search the web for it" on the page, and the drawing step look further, with your own Claude Code:

1. The model searches the web and names a page or a data sheet, with a quote for every number.
2. Code opens that page itself. It has to be public and `https`.
3. A number only counts if its quote is on the page and the number is in the quote. Everything else is thrown away.

That proves that the page says it. It doesn't prove that the page is right, or that the shop delivers.

## What to watch out for

- Prices are from the day in the list and in US dollars. They change.
- Sources leave things out. When a part has no size, weight or price, the list says so instead of guessing.
- A search looks at words and numbers. "12 V" finds what runs on 12 V, "2 A" what gives at least 2 A. Look at the data sheet before you order.
- JLCPCB's parts are for boards that get soldered. Many are a few millimeters wide.
- Good lists of small batteries, small brushless motors, small ESCs and industrial encoders are still missing.
