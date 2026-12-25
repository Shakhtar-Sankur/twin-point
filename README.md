# Twin-Point: a radar corner reflector that measures its own tilt

Satellite radar can track a bridge or building to millimetres if a bright corner reflector is mounted on it. But a reflector
that is knocked, shifts in wind or settles on its mount gives a false movement, and nobody can tell from the radar alone.

Twin-Point pairs the reflector with a small sensor node (ADXL355 tilt sensor, temperature, 4G, solar). The node:
- records its attitude every 10 minutes, and once a minute from 5 minutes before to 5 minutes after each Sentinel-1 pass;
- **corrects each pass** for the measured tilt;
- **certifies or rejects** passes where the reflector was disturbed;
- uploads immediately if the mean tilt jumps by more than 0.05°.

## Sealed Structural Watch: evidence from sensor to satellite

Twin-Point's readings are only useful as evidence if nobody can quietly change them later. So the node keeps a
**signed, hash-chained field log**, and a **sealed evidence record** ties it to the satellite result:

1. **On the node** (`firmware/include/fieldlog.h`, Monocypher): every tilt reading is packed into 35 fixed bytes and added to a
   SHA-512 hash chain. Each upload batch is signed with the node's own Ed25519 key, which the node creates from its hardware random
   generator on first boot and never sends out.
2. **`fieldlog.py`** verifies every signature, every chain value and the sequence numbers. It then decides, for every Sentinel-1 pass:
   **accepted** (with the line-of-sight correction for the reflector's own tilt) or **rejected** (no reading, knock flagged, unsteady
   in wind, or the mount has stepped).
3. **`sealed_watch.py`** signs one record joining the verified field log (pinned to its last chain value), the per-pass decisions,
   and the fingerprint of a [Satellite Evidence Seal](https://github.com/Shakhtar-Sankur/satellite-evidence-seal) for the radar result.
   `verify` re-checks all of it.

**Tested**
- `tests/test_fieldlog_c_vs_python.py`: the firmware's C code, built on a desktop, gives **identical chain values and signatures** to
  the Python verifier on 45 of 45 batches.
- `tests/test_fieldlog_tamper.py`: an edited, deleted, swapped or re-timed reading, a flipped disturbance flag, a removed batch, a
  changed header and a log re-signed with another key are all rejected. The untouched log is accepted.
- `tests/test_sealed_watch.py`: readings cut off the end of the log, an edited reading, an edited record summary, a rejected pass
  marked accepted, and a different satellite seal are all rejected.
- `python fieldlog.py demo out/`: a synthetic 60-day pier log with a knock, a windy pass and a power cut. 7 of 10 passes are accepted
  with tilt correction, and the 3 others are rejected with the right reason.

Status: the signing code is verified on a desktop. The full ESP32 firmware build and bench test with real hardware are next.

## Prior art (honest note)

A reflector that carries tilt or orientation monitoring is **not new**:
- [CN225101373U](https://eureka.patsnap.com/patent/CN225101373U) combines a corner reflector with GNSS, fibre-optic strain and tilt sensors for slope monitoring.
- A [US patent document](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12607711) describes a SAR corner reflector with orientation (pitch, roll, yaw) monitoring points and a GNSS mount.
- See also [CN104483672A](https://patents.google.com/patent/CN104483672A/zh), [CN121720441B](https://eureka.patsnap.com/patent/CN121720441B) and the [Hong Kong reflector study](https://onlinelibrary.wiley.com/doi/10.1155/2013/191685).

Web searches (December 2026) did not find two things: per-pass correction, certification or rejection from readings taken at the exact
Sentinel-1 pass time, and a signed, hash-chained field log bound to a reproducible, sealed radar result. These were web searches,
not a review of full patent texts, so no novelty is claimed.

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
| `fieldlog.py` | verify a node's signed log; accept or reject each satellite pass |
| `sealed_watch.py` | signed evidence record joining field log, pass decisions and a Satellite Evidence Seal |
| `firmware/include/fieldlog.h`, `firmware/lib/monocypher/` | on-node signing and hash chain (Monocypher, BSD-2 / CC0) |
| `tests/` | C-vs-Python identity test and tamper tests |

Status: design v0.1 with signed field log; the bench build is next. Not yet field-tested. It is a monitoring aid, never a safety rating. Mounting on any
structure needs the owner's permission and a qualified engineer's approval of fixing and wind load.

## Licence
MIT (hardware design, firmware and software).
