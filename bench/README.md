# Benchmarks behind the v2 address format

These measurements decided that v2 ships **every known address, losslessly** ([addrpack](../docs/addrpack.md)) rather than an interpolated approximation. They ran on the OSM inputs of release osm-20261114-v1 (5,241,030 addresses). Recorded results are in [results/](results/).

## Run

```sh
WORK=work python3 bench/interp.py split   # needs $WORK/pip/assigned.pkl from scripts/counties.py
WORK=work python3 bench/interp.py run     # results/<county>.json
WORK=work bench/sizes.sh                  # results/tw-sizes.txt: name, raw, zstd -19, Brotli 11 (bytes)
WORK=work python3 bench/streets.py        # street-name spread across counties, POI duplicate census
```

The benchmark's binary encoding is a simpler relative of addrpack, used here only to compare variants.

## What was measured

**House-number formats** in this data:
- **Lanes and alleys:** 巷 and 弄 are part of the street name (45% and 12% of doors).
- **之N sub-numbers:** 19.5% of doors.
- **No single number:** 0.14% of doors (e.g. `76;78`).

So the interpolation sequence is (street including lane and alley, prefix 臨/建, odd or even side), ordered by number.

**Variants:**
- `lossless`: every door with its point.
- `q5` and `q10`: every door, with coordinates snapped to a 5 or 10 m grid.
- `bN`: the fewest anchors such that every door reconstructs within N m by linear interpolation between anchors of its sequence.

In every variant, which numbers exist is kept losslessly.

| Variant | Coordinates kept | Error | Binary, Brotli | Binary, raw |
| --- | --- | --- | --- | --- |
| lossless | 100% | 0 | 11.4 MB | 24.8 MB |
| q5 | 100% | median 2.0 m, max 3.0 m | 9.5 MB | 24.8 MB |
| q10 | 100% | median 3.8 m, max 6.1 m | 8.0 MB | 24.8 MB |
| b5 | 47.9% | max 5 m | 9.9 MB | 19.4 MB |
| b10 | 39.2% | max 10 m | 9.1 MB | 18.6 MB |
| b25 | 28.0% | max 25 m | 7.8 MB | 17.5 MB |
| b50 | 21.5% | max 50 m | 6.9 MB | 16.8 MB |

**Size:** the house-number identities dominate. Dropping 60–80% of the coordinates saves only 20–40% of the bytes, so lossless won.

**Estimating a number not in the data** (leave-one-out from its two neighbours on the same side):

| Area | Median | p95 |
| --- | --- | --- |
| Taipei | 2.4 m | 22 m |
| New Taipei | 1.8 m | 43 m |
| Taichung | 1.5 m | 39 m |
| Kaohsiung | 1.0 m | 35 m |
| Tainan | 1.9 m | 60 m |
| Hualien | 3.6 m | 114 m |
| Kinmen | 13.6 m | 131 m |
| Nantou | 12.6 m | 536 m |

- **Best:** lanes and alleys do better than main streets.
- **Worst:** 之N numbers on main streets do worst.

Error is measured against the source points, not surveyed truth.

**Street names:**
- 30,476 distinct street names (lanes and alleys folded into their street); 26,662 (87%) occur in one county only.
- The common ones are everywhere: 中正路 is in 22 counties and 185 districts.

**POI duplicates:** 22% of POIs have a same-name POI within 50 m, nearly always in the same category. v2 merges them.

**Aliases:** 22% of POIs carry a Chinese alias (`alt_name`, `short_name`, `brand`…). [results/aliases.json](results/aliases.json) counts them by key.
