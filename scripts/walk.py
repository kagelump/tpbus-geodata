"""Walking graph (walkpack, docs/walkpack.md) for on-device pedestrian routing, from an OSM extract.

    python3 scripts/walk.py tpe-ntpc.osm.pbf out/osm.TPE-NWT.walk.bin [--bbox 121.25,24.64,122.02,25.31]

Keeps the ways a person may walk on, joins them at shared nodes, merges chains of degree-2 nodes into one edge (their points
become the edge's shape) and drops tiny disconnected pieces. Each edge carries its length and a kind (road, footway, steps,
crossing with or without signals, elevator...) so the app sets pace and penalties itself. Nodes are written in Hilbert order so
neighbours sit close in memory and the file compresses well.
"""

from __future__ import annotations

import argparse
import array
import json
import math
import struct
import sys
import time

import osmium

SCALE = 1_000_000  # coordinates are integer micro-degrees
MAGIC = b'TPWK'
VERSION = 1

# Edge kinds (low 4 bits of the flag byte). Keep in sync with docs/walkpack.md and the app's reader.
(
    K_ROAD,
    K_FOOTWAY,
    K_STEPS,
    K_ELEVATOR,
    K_CROSSING,
    K_CROSSING_SIGNALS,
    K_CROSSING_MARKED,
    K_CROSSING_UNMARKED,
    K_TRAIL,
    K_ESCALATOR,
    K_MAJOR_ROAD,
) = range(11)
# High bits
F_SIDEWALK_SEPARATE = 0x10  # a road whose sidewalks are mapped as their own ways
F_INDOOR = 0x20  # indoor or covered (corridor, indoor=yes, covered=yes, tunnel=building_passage)
F_BUSY = 0x40  # a road with fast traffic (primary and up) and no mapped sidewalk: walking along or across it is less certain
F_ONEWAY = 0x80  # walkable only from u to v (conveying escalators, oneway:foot)
REVERSE = 0x100  # build-time only: walk_way's mark for a way to flip before use

WALK_HW = {
    'footway',
    'path',
    'pedestrian',
    'steps',
    'living_street',
    'residential',
    'service',
    'unclassified',
    'tertiary',
    'tertiary_link',
    'secondary',
    'secondary_link',
    'primary',
    'primary_link',
    'trunk',
    'trunk_link',
    'road',
    'track',
    'cycleway',
    'corridor',
    'elevator',
    'platform',
    'bridleway',
}
BUSY_HW = {'primary', 'primary_link', 'trunk', 'trunk_link'}
# Roads too wide to cross anywhere: a walk changes sides only at a junction
MAJOR_HW = BUSY_HW | {'secondary', 'secondary_link'}
FOOT_YES = {'yes', 'designated', 'permissive', 'official', 'destination'}
NO = {'no', 'private'}
SIDEWALK_KEYS = ('sidewalk', 'sidewalk:both', 'sidewalk:left', 'sidewalk:right')


def walk_way(tags) -> int | None:
    """The flag byte for a walkable way, or None."""
    hw = tags.get('highway')
    foot = tags.get('foot')
    if hw not in WALK_HW:
        # pedestrian areas and platforms mapped without highway=*
        if tags.get('railway') == 'platform' or tags.get('public_transport') == 'platform':
            hw = 'platform'
        else:
            return None
    if foot in NO or foot == 'use_sidepath':
        return None
    if tags.get('access') in NO and foot not in FOOT_YES:
        return None
    if tags.get('motorroad') == 'yes' and foot not in FOOT_YES:
        return None
    if tags.get('area') == 'yes' and hw not in ('pedestrian', 'footway', 'platform'):
        return None
    if hw in ('trunk', 'trunk_link') and foot not in FOOT_YES and tags.get('sidewalk') in (None, 'no', 'none'):
        # Taiwan's trunk roads in town are mostly walkable streets, but elevated or tunnelled ones are not
        if tags.get('bridge') or tags.get('tunnel') or tags.get('layer', '0') not in ('0', ''):
            return None
    if tags.get('highway') == 'cycleway' and foot not in FOOT_YES and foot is not None:
        return None
    fp = tags.get('footway')
    crossing = tags.get('crossing')
    kind = K_ROAD
    if hw == 'steps':
        kind = K_STEPS
    elif hw == 'elevator':
        kind = K_ELEVATOR
    elif hw in ('footway', 'path', 'cycleway') and (
        fp == 'crossing' or tags.get('path') == 'crossing' or tags.get('cycleway') == 'crossing'
    ):
        kind = crossing_kind(crossing, tags.get('crossing:signals'))
        if kind < 0:
            return None  # crossing=no: mapped as a place where crossing is not allowed
    elif hw in ('path', 'track', 'bridleway'):
        kind = (
            K_TRAIL if (tags.get('sac_scale') or hw == 'track' or tags.get('surface') in ('ground', 'dirt', 'grass', 'mud')) else K_FOOTWAY
        )
    elif hw in ('footway', 'pedestrian', 'corridor', 'platform', 'cycleway', 'living_street'):
        kind = K_FOOTWAY
    if kind == K_ROAD and hw in MAJOR_HW:
        kind = K_MAJOR_ROAD
    if tags.get('conveying') in ('yes', 'forward', 'backward', 'reversible'):
        kind = K_ESCALATOR
    flags = kind
    if any(tags.get(k) == 'separate' for k in SIDEWALK_KEYS):
        flags |= F_SIDEWALK_SEPARATE
    elif hw in BUSY_HW and not any(tags.get(k) in ('both', 'left', 'right', 'yes') for k in SIDEWALK_KEYS):
        flags |= F_BUSY
    if (
        hw == 'corridor'
        or tags.get('indoor') not in (None, 'no')
        or tags.get('covered') == 'yes'
        or tags.get('tunnel') == 'building_passage'
    ):
        flags |= F_INDOOR
    if tags.get('oneway:foot') == 'yes' or tags.get('conveying') == 'forward':
        flags |= F_ONEWAY
    elif tags.get('oneway:foot') == '-1' or tags.get('conveying') == 'backward':
        flags |= F_ONEWAY | REVERSE  # one-way against the way's drawing direction: the caller flips the way
    return flags


def crossing_kind(crossing, signals) -> int:
    if crossing == 'traffic_signals' or signals == 'yes':
        return K_CROSSING_SIGNALS
    if crossing in ('marked', 'zebra', 'uncontrolled'):
        return K_CROSSING_MARKED
    if crossing == 'unmarked':
        return K_CROSSING_UNMARKED
    if crossing == 'no':
        return -1
    return K_CROSSING


def node_crossing(tags) -> int | None:
    """A crossing kind for a tagged node (applied to the crossing way's edges), or None."""
    if tags.get('highway') == 'crossing' or 'crossing' in tags:
        return crossing_kind(tags.get('crossing'), tags.get('crossing:signals'))
    if tags.get('highway') == 'traffic_signals' and tags.get('traffic_signals') in (None, 'signal', 'crossing'):
        return K_CROSSING_SIGNALS
    return None


def hilbert(x: int, y: int, order: int = 16) -> int:
    d = 0
    s = 1 << (order - 1)
    while s:
        rx = 1 if x & s else 0
        ry = 1 if y & s else 0
        d += s * s * ((3 * rx) ^ ry)
        if ry == 0:
            if rx == 1:
                x = s - 1 - x
                y = s - 1 - y
            x, y = y, x
        s >>= 1
    return d


def hav(lat1, lon1, lat2, lon2) -> float:
    """Metres between two points given in micro-degrees (equirectangular: fine at street scale)."""
    k = math.pi / 180 / SCALE
    x = (lon2 - lon1) * k * math.cos((lat1 + lat2) * 0.5 * k)
    y = (lat2 - lat1) * k
    return 6_371_008.8 * math.hypot(x, y)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('pbf')
    ap.add_argument('out')
    ap.add_argument('--bbox', default='121.25,24.64,122.02,25.31', help='minLon,minLat,maxLon,maxLat')
    ap.add_argument('--min-component-m', type=float, default=300, help='drop disconnected pieces shorter than this in total')
    ap.add_argument('--stats', help='write build statistics (JSON) here')
    a = ap.parse_args()
    min_lon, min_lat, max_lon, max_lat = (round(float(v) * SCALE) for v in a.bbox.split(','))
    t0 = time.time()

    # Pass: ways with locations. Nodes come first in a PBF, so tagged crossing nodes are known before the ways that use them.
    crossing_nodes: dict[int, int] = {}
    ways: list[tuple[int, array.array, list[tuple[int, int]]]] = []  # (flags, node ids, coords)
    use: dict[int, int] = {}  # how many times each node appears on kept ways
    ends: set[int] = set()  # way ends
    fp = osmium.FileProcessor(a.pbf).with_locations()
    for o in fp:
        if o.is_node():
            if o.tags:
                k = node_crossing(o.tags)
                if k is not None:
                    crossing_nodes[o.id] = k
            continue
        if not o.is_way():
            continue
        tags = o.tags
        if 'highway' not in tags and 'railway' not in tags and 'public_transport' not in tags:
            continue
        flags = walk_way(tags)
        if flags is None:
            continue
        ids = array.array('q')
        pts = []
        for n in o.nodes:
            if not n.location.valid():
                continue
            la, lo = round(n.location.lat * SCALE), round(n.location.lon * SCALE)
            if ids and ids[-1] == n.ref:
                continue
            ids.append(n.ref)
            pts.append((la, lo))
        if len(ids) < 2:
            continue
        if flags & REVERSE:
            flags &= 0xFF
            ids.reverse()
            pts.reverse()
        # clip: keep the way if any point is inside the box (pieces outside are pruned with their component if disconnected)
        if not any(min_lat <= la <= max_lat and min_lon <= lo <= max_lon for la, lo in pts):
            continue
        ways.append((flags, ids, pts))
        for n in ids:
            use[n] = use.get(n, 0) + 1
        ends.add(ids[0])
        ends.add(ids[-1])
    print(
        f'{len(ways):,} walkable ways, {len(use):,} nodes, {len(crossing_nodes):,} crossing nodes ({time.time() - t0:.0f} s)',
        file=sys.stderr,
    )

    # A crossing way with no tag of its own takes its crossing kind from a crossing node on it.
    for wi, (flags, ids, pts) in enumerate(ways):
        if flags & 0x0F == K_CROSSING:
            for n in ids:
                k = crossing_nodes.get(n)
                if k is not None and k >= 0 and k != K_CROSSING:
                    ways[wi] = ((flags & 0xF0) | k, ids, pts)
                    break

    # Graph nodes: way ends, and nodes on more than one way (or twice on one).
    is_vertex = ends | {n for n, u in use.items() if u > 1}
    vid: dict[int, int] = {}
    vlat = array.array('i')
    vlon = array.array('i')
    edges = []  # (u, v, length_m, flags, interior points)

    def vertex(n, p):
        i = vid.get(n)
        if i is None:
            i = vid[n] = len(vlat)
            vlat.append(p[0])
            vlon.append(p[1])
        return i

    for flags, ids, pts in ways:
        start = 0
        for i in range(1, len(ids)):
            if ids[i] in is_vertex or i == len(ids) - 1:
                seg = pts[start : i + 1]
                if ids[start] != ids[i] or len(seg) > 2:
                    length = sum(hav(*seg[j], *seg[j + 1]) for j in range(len(seg) - 1))
                    u, v = vertex(ids[start], pts[start]), vertex(ids[i], pts[i])
                    if u != v:
                        edges.append([u, v, length, flags, seg[1:-1]])
                    elif len(seg) > 3:
                        # a closed loop: split it at its middle point so it is two edges between distinct vertices
                        mid = len(seg) // 2
                        w = vertex(ids[start + mid], pts[start + mid])
                        for a_, b_, part in ((u, w, seg[: mid + 1]), (w, v, seg[mid:])):
                            edges.append([a_, b_, sum(hav(*part[j], *part[j + 1]) for j in range(len(part) - 1)), flags, part[1:-1]])
                start = i
    n_v = len(vlat)
    print(f'{n_v:,} vertices, {len(edges):,} edges before pruning', file=sys.stderr)

    # Drop exact duplicates (the same way mapped twice): same ends, flags and shape. Parallel ways of different shape both stay.
    best: dict[tuple, list] = {}
    for e in edges:
        if e[3] & F_ONEWAY or e[0] <= e[1]:
            key = (e[0], e[1], e[3], tuple(e[4]))
        else:
            key = (e[1], e[0], e[3], tuple(e[4][::-1]))
        if key not in best or e[2] < best[key][2]:
            best[key] = e
    edges = list(best.values())

    # Components (union-find), drop small ones.
    parent = list(range(n_v))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in edges:
        ra, rb = find(e[0]), find(e[1])
        if ra != rb:
            parent[ra] = rb
    comp_len: dict[int, float] = {}
    for e in edges:
        r = find(e[0])
        comp_len[r] = comp_len.get(r, 0) + e[2]
    keep_comp = {r for r, L in comp_len.items() if L >= a.min_component_m}
    dropped = sum(1 for e in edges if find(e[0]) not in keep_comp)
    edges = [e for e in edges if find(e[0]) in keep_comp]
    # Also drop components wholly outside the box (pieces that only touched it).
    inside = set()
    for e in edges:
        pts = [(vlat[e[0]], vlon[e[0]]), (vlat[e[1]], vlon[e[1]])] + e[4]
        if any(min_lat <= la <= max_lat and min_lon <= lo <= max_lon for la, lo in pts):
            inside.add(find(e[0]))
    edges = [e for e in edges if find(e[0]) in inside]
    print(f'dropped {dropped:,} edges in {len(comp_len) - len(keep_comp):,} small components', file=sys.stderr)

    # Contract degree-2 vertices between edges of the same flags (crossings, steps etc. keep their own edges).
    adj: dict[int, list[int]] = {}
    for ei, e in enumerate(edges):
        adj.setdefault(e[0], []).append(ei)
        adj.setdefault(e[1], []).append(ei)
    alive = [True] * len(edges)
    for vtx in list(adj):
        inc = [ei for ei in adj[vtx] if alive[ei]]  # read live: earlier merges rewrite their far ends' lists
        if len(inc) != 2 or inc[0] == inc[1]:
            continue
        e1, e2 = edges[inc[0]], edges[inc[1]]
        if e1[3] != e2[3] or (e1[3] & F_ONEWAY):
            continue
        # orient e1 to end at vtx, e2 to start at vtx
        a1 = e1 if e1[1] == vtx else [e1[1], e1[0], e1[2], e1[3], e1[4][::-1]]
        a2 = e2 if e2[0] == vtx else [e2[1], e2[0], e2[2], e2[3], e2[4][::-1]]
        if a1[0] == a2[1]:
            continue  # would make a loop
        merged = [a1[0], a2[1], a1[2] + a2[2], a1[3], a1[4] + [(vlat[vtx], vlon[vtx])] + a2[4]]
        edges[inc[0]] = merged
        alive[inc[1]] = False
        adj[vtx] = []
        # the far end of e2 now points at inc[0]
        far = a2[1]
        adj[far][:] = [inc[0] if x == inc[1] else x for x in adj[far]]
    edges = [e for ei, e in enumerate(edges) if alive[ei]]

    # Split edges whose length or a shape delta would overflow the format.
    out_edges = []
    for e in edges:
        raw = [(vlat[e[0]], vlon[e[0]])] + e[4] + [(vlat[e[1]], vlon[e[1]])]
        # add points along long segments, so every stored step fits int16 and an edge can be cut under 6.5 km
        pts = [raw[0]]
        for j in range(1, len(raw)):
            (la0, lo0), (la1, lo1) = raw[j - 1], raw[j]
            parts = max(1, math.ceil(max(abs(la1 - la0), abs(lo1 - lo0)) / 30000), math.ceil(hav(la0, lo0, la1, lo1) / 3000))
            for k in range(1, parts):
                pts.append((la0 + (la1 - la0) * k // parts, lo0 + (lo1 - lo0) * k // parts))
            pts.append(raw[j])
        cur = [pts[0]]
        cur_u = e[0]
        acc = 0.0
        for j in range(1, len(pts)):
            d = hav(*pts[j - 1], *pts[j])
            if acc + d > 6500 and len(cur) > 1:
                # cut here at the previous point: it becomes a vertex
                p = cur[-1]
                w = len(vlat)
                vlat.append(p[0])
                vlon.append(p[1])
                out_edges.append([cur_u, w, acc, e[3], cur[1:-1]])
                cur_u, cur, acc = w, [p], 0.0
            cur.append(pts[j])
            acc += d
        out_edges.append([cur_u, e[1], acc, e[3], cur[1:-1]])
    edges = out_edges

    # Renumber used vertices in Hilbert order.
    used = sorted({e[0] for e in edges} | {e[1] for e in edges})
    span_lat = max_lat - min_lat + 1
    span_lon = max_lon - min_lon + 1

    def hkey(vi):
        x = min(65535, max(0, (vlon[vi] - min_lon) * 65536 // span_lon))
        y = min(65535, max(0, (vlat[vi] - min_lat) * 65536 // span_lat))
        return hilbert(x, y)

    used.sort(key=hkey)
    new = {old: i for i, old in enumerate(used)}
    N = len(used)
    for e in edges:
        e[0], e[1] = new[e[0]], new[e[1]]
    # edges sorted by their first vertex for locality; undirected edges are stored once, u < v unless one-way
    for e in edges:
        if not (e[3] & F_ONEWAY) and e[0] > e[1]:
            e[0], e[1], e[4] = e[1], e[0], e[4][::-1]
    edges.sort(key=lambda e: (e[0], e[1]))
    E = len(edges)

    lat = array.array('i', (vlat[o] for o in used))
    lon = array.array('i', (vlon[o] for o in used))
    eu = array.array('I', (e[0] for e in edges))
    ev = array.array('I', (e[1] for e in edges))
    elen = array.array('H', (min(65535, max(1, round(e[2] * 10))) for e in edges))
    eflags = array.array('B', (e[3] for e in edges))
    goff = array.array('I', [0])
    geom = array.array('h')
    for e in edges:
        prev = (lat[e[0]], lon[e[0]])
        for p in e[4]:
            geom.append(p[0] - prev[0])
            geom.append(p[1] - prev[1])
            prev = p
        goff.append(len(geom) // 2)
    G = len(geom) // 2
    for arr in (lat, lon, eu, ev, elen, eflags, goff, geom):
        if sys.byteorder != 'little':
            arr.byteswap()

    header = struct.pack('<4sIIIIIiiii', MAGIC, VERSION, N, E, G, SCALE, min_lat, min_lon, max_lat, max_lon)
    header += b'\0' * (64 - len(header))
    parts = [header]

    def add(b: bytes):
        parts.append(b)
        pad = (-len(b)) % 4
        if pad:
            parts.append(b'\0' * pad)

    for arr in (lat, lon, eu, ev, elen, eflags, goff, geom):
        add(arr.tobytes())
    blob = b''.join(parts)
    with open(a.out, 'wb') as f:
        f.write(blob)

    kinds = [0] * 16
    klen = [0.0] * 16
    for e in edges:
        kinds[e[3] & 15] += 1
        klen[e[3] & 15] += e[2]
    names = [
        'road',
        'footway',
        'steps',
        'elevator',
        'crossing',
        'crossing_signals',
        'crossing_marked',
        'crossing_unmarked',
        'trail',
        'escalator',
        'major_road',
    ]
    stats = {
        'nodes': N,
        'edges': E,
        'shapePoints': G,
        'bytes': len(blob),
        'km': round(sum(klen) / 1000, 1),
        'byKind': {names[k]: {'edges': kinds[k], 'km': round(klen[k] / 1000, 1)} for k in range(len(names)) if kinds[k]},
        'flags': {
            'sidewalkSeparate': sum(1 for e in edges if e[3] & F_SIDEWALK_SEPARATE),
            'indoor': sum(1 for e in edges if e[3] & F_INDOOR),
            'busy': sum(1 for e in edges if e[3] & F_BUSY),
            'oneway': sum(1 for e in edges if e[3] & F_ONEWAY),
        },
        'seconds': round(time.time() - t0, 1),
    }
    print(json.dumps(stats, indent=1), file=sys.stderr)
    if a.stats:
        with open(a.stats, 'w') as f:
            json.dump(stats, f, indent=1)


if __name__ == '__main__':
    main()
