# Twin-Point: a radar corner reflector that measures its own tilt

Satellite radar can track a bridge or building to millimetres if a bright corner reflector is mounted on it. But a reflector
that is knocked, shifts in wind or settles on its mount gives a false movement, and nobody can tell from the radar alone.

Twin-Point pairs the reflector with a small sensor node (ADXL355 tilt sensor, temperature, 4G, solar). The node:
- records its attitude every 10 minutes, and once a minute from 5 minutes before to 5 minutes after each Sentinel-1 pass;
- **corrects each pass** for the measured tilt;
- **certifies or rejects** passes where the reflector was disturbed;
- uploads immediately if the mean tilt jumps by more than 0.05°.

## Contents

| path | what |
|---|---|
| `docs/Twin-Point-Reflector-Design-v0.1.pdf` | design, error budget, comparison with known reflectors |
| `docs/Twin-Point-Build-Pack-v0.1.pdf` | build steps, firmware behaviour, bench tests |
| `docs/Twin-Point-Parts-List.pdf` | parts and prices (India, Dec 2026) |
| `firmware/` | PlatformIO firmware (`main.cpp`, ADXL355 driver, `config.h`) |
| `twinpoint.py` | reflector geometry and pass correction |
| `sitecfg.py` | `python3 sitecfg.py LAT LON name` writes a site header with that site's Sentinel-1 pass times |
| `sites/` | example site headers (Kolkata, Bhubaneswar, Doha, Houston, London, Nairobi, São Paulo, Sydney, Tokyo) |
| `bench.py` | bench test: known tilt steps from feeler gauges under one end |

Status: design v0.1; the bench build is next. Not yet field-tested. It is a monitoring aid, never a safety rating. Mounting on any
structure needs the owner's permission and a qualified engineer's approval of fixing and wind load.

## Licence
MIT (hardware design, firmware and software).
