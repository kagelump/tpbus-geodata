# walkpack: the walking graph (version 1)

A compact pedestrian graph from OpenStreetMap for routing on a phone: walking times and paths between a rider, bus stops and places. [scripts/walk.py](../scripts/walk.py) writes it; the app's reader is `app/src/core/walking/pack.ts` in [tpbus-public](https://github.com/kagelump/tpbus-public).

It is part of the `osm` layer (ODbL 1.0, credit "© OpenStreetMap contributors").

## Layout

All little-endian. A 64-byte header, then eight arrays, each starting on a 4-byte boundary (zero padding after an array whose byte length is not a multiple of 4). The file is meant to be read in place: a reader makes typed-array views over the bytes and decodes nothing.

| Offset | Type | Field |
| --- | --- | --- |
| 0 | 4 bytes | magic `TPWK` |
| 4 | u32 | version (1) |
| 8 | u32 | `N` nodes |
| 12 | u32 | `E` edges |
| 16 | u32 | `G` shape points |
| 20 | u32 | coordinate scale (1,000,000: micro-degrees) |
| 24 | i32 ×4 | the clip box: min lat, min lon, max lat, max lon (scaled) |
| 40 | | zero to 64 |

Then:

| Array | Type | Count | Meaning |
| --- | --- | --- | --- |
| `lat` | i32 | N | node latitude (scaled) |
| `lon` | i32 | N | node longitude (scaled) |
| `u` | u32 | E | edge's first node |
| `v` | u32 | E | edge's second node |
| `len` | u16 | E | length in decimetres (edges over 6.5 km are split) |
| `flags` | u8 | E | kind and flags, below |
| `shapeAt` | u32 | E + 1 | edge `e`'s shape points are `shapeAt[e] .. shapeAt[e+1]` |
| `shape` | i16 | 2G | (dlat, dlon) pairs: each point minus the previous one, the first minus node `u` |

An edge's line is node `u`, its shape points, node `v`.

**Nodes** are junctions and way ends, numbered in Hilbert-curve order over the clip box, so nodes near each other on the ground are near each other in the arrays. Chains of points between junctions are merged into one edge when the ways have the same flags. **Edges** are undirected unless flagged one-way (then `u` → `v` only), and sorted by `u`.

## Flags

Low 4 bits, the kind:

| Value | Kind | From OSM |
| --- | --- | --- |
| 0 | road | a minor street walked along (residential, tertiary, unclassified, service...) |
| 1 | footway | footway, pedestrian, living_street, corridor, platform, cycleway allowing feet, a paved path |
| 2 | steps | highway=steps |
| 3 | elevator | highway=elevator |
| 4 | crossing, control unknown | footway=crossing with no crossing=* |
| 5 | crossing with signals | crossing=traffic_signals or crossing:signals=yes (on the way, or on a crossing node of it) |
| 6 | marked crossing | crossing=marked, zebra or uncontrolled |
| 7 | unmarked crossing | crossing=unmarked |
| 8 | trail | track, or a path with sac_scale or an unpaved surface |
| 9 | escalator | conveying=* |
| 10 | major road | primary, secondary, trunk and their links: too wide to cross mid-block, so a walk should change sides only at a junction |

High bits:

| Bit | Meaning |
| --- | --- |
| 0x10 | a road whose sidewalks are mapped as separate ways (sidewalk=separate) |
| 0x20 | indoor or covered (corridor, indoor=*, covered=yes, tunnel=building_passage) |
| 0x40 | primary or trunk road with no sidewalk mapped |
| 0x80 | one-way for walkers (oneway:foot=yes, conveying=forward): `u` → `v` only |

The file stores what the map says, not times: the app sets pace, waits at crossings and the cost of stairs itself.

## What is walkable

Ways with `highway` in footway, path, pedestrian, steps, living_street, residential, service, unclassified, tertiary, secondary, primary, trunk (and their `_link`s), road, track, cycleway, corridor, elevator, platform, bridleway; also `railway=platform` and `public_transport=platform`. Left out: motorways, `foot=no`, `foot=use_sidepath`, `access=no|private` without a `foot=yes|designated|permissive`, `motorroad=yes`, and trunk roads on bridges, in tunnels or on another layer with no sidewalk mapped (Taipei's elevated expressways).

Pieces of the graph shorter than 300 m in total are dropped, as are pieces wholly outside the clip box.

## Known limits

- **Road sides:** a street with no separate sidewalks is one centreline. The app keeps walks from crossing a major road (kind 10) mid-block between two points on the same edge, but cannot tell which side a walker is on elsewhere. Where sidewalks are mapped (sidewalk=separate), walks must use a mapped crossing.
- **Signal waits** are an average, not the signal's timing.
- **Arcades (騎樓)** are walkable but rarely mapped as such; they do not change times.
- **Indoor MRT corridors** are only as complete as OSM's station mapping.
