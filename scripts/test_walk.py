"""Builds a walkpack from a tiny OSM file and checks what it keeps, merges and flags. Needs pyosmium."""

import os
import struct
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
OSM = """<?xml version="1.0" encoding="UTF-8"?>
<osm version="0.6" generator="test">
 <node id="1" lat="25.0400" lon="121.5000" version="1"/>
 <node id="2" lat="25.0400" lon="121.5010" version="1"/>
 <node id="3" lat="25.0400" lon="121.5020" version="1"/>
 <node id="4" lat="25.0402" lon="121.5000" version="1"/>
 <node id="5" lat="25.0402" lon="121.5020" version="1"/>
 <node id="6" lat="25.0401" lon="121.5020" version="1"><tag k="highway" v="crossing"/><tag k="crossing" v="traffic_signals"/></node>
 <node id="7" lat="25.0500" lon="121.5000" version="1"/>
 <node id="8" lat="25.0500" lon="121.5100" version="1"/>
 <node id="9" lat="25.0300" lon="121.5000" version="1"/>
 <way id="10" version="1"><nd ref="1"/><nd ref="2"/><nd ref="3"/><tag k="highway" v="footway"/></way>
 <way id="11" version="1"><nd ref="4"/><nd ref="5"/><tag k="highway" v="footway"/></way>
 <way id="12" version="1"><nd ref="3"/><nd ref="6"/><nd ref="5"/><tag k="highway" v="footway"/><tag k="footway" v="crossing"/></way>
 <way id="13" version="1"><nd ref="1"/><nd ref="4"/><tag k="highway" v="steps"/></way>
 <way id="14" version="1"><nd ref="7"/><nd ref="8"/><tag k="highway" v="motorway"/></way>
 <way id="15" version="1"><nd ref="1"/><nd ref="7"/><tag k="highway" v="residential"/><tag k="sidewalk" v="separate"/></way>
 <way id="16" version="1"><nd ref="1"/><nd ref="9"/><tag k="highway" v="primary"/></way>
 <way id="17" version="1"><nd ref="2"/><nd ref="9"/><tag k="highway" v="service"/><tag k="access" v="private"/></way>
</osm>
"""


def build(osm: str) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        src, out = os.path.join(d, 't.osm'), os.path.join(d, 't.bin')
        with open(src, 'w') as f:
            f.write(osm)
        subprocess.run(
            [sys.executable, os.path.join(HERE, 'walk.py'), src, out, '--min-component-m', '10'], check=True, capture_output=True
        )
        with open(out, 'rb') as f:
            return f.read()


def read(b: bytes):
    """Nodes and edges of a walkpack: [(lat, lon)], [(u, v, len_dm, flags, shape point count)]."""
    n, e = struct.unpack_from('<II', b, 8)
    at = 64
    lat = struct.unpack_from(f'<{n}i', b, at)
    at += 4 * n
    lon = struct.unpack_from(f'<{n}i', b, at)
    at += 4 * n
    u = struct.unpack_from(f'<{e}I', b, at)
    at += 4 * e
    v = struct.unpack_from(f'<{e}I', b, at)
    at += 4 * e
    ln = struct.unpack_from(f'<{e}H', b, at)
    at += (2 * e + 3) & ~3
    fl = b[at : at + e]
    at += (e + 3) & ~3
    sa = struct.unpack_from(f'<{e + 1}I', b, at)
    return list(zip(lat, lon)), [(u[i], v[i], ln[i], fl[i], sa[i + 1] - sa[i]) for i in range(e)]


def osm(nodes, ways) -> str:
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<osm version="0.6" generator="test">']
    out += [f' <node id="{i}" lat="{la}" lon="{lo}" version="1"/>' for i, (la, lo) in nodes.items()]
    for wi, (refs, tags) in enumerate(ways):
        body = ''.join(f'<nd ref="{r}"/>' for r in refs) + ''.join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
        out.append(f' <way id="{100 + wi}" version="1">{body}</way>')
    return '\n'.join(out + ['</osm>'])


FOOT = {'highway': 'footway'}


class WalkTest(unittest.TestCase):
    def test_junctions_survive_contraction(self):
        # a chain A-B-C with two more footways at C: C stays a junction with three edges
        nodes = {1: (25.0, 121.5), 2: (25.0, 121.501), 3: (25.0, 121.502), 4: (25.001, 121.502), 5: (24.999, 121.502)}
        _, edges = read(build(osm(nodes, [([1, 2], FOOT), ([2, 3], FOOT), ([3, 4], FOOT), ([3, 5], FOOT)])))
        self.assertEqual(len(edges), 3)
        degree = {}
        for u, v, *_ in edges:
            degree[u] = degree.get(u, 0) + 1
            degree[v] = degree.get(v, 0) + 1
        self.assertEqual(sorted(degree.values()), [1, 1, 1, 3])

    def test_loop_keeps_both_halves(self):
        nodes = {1: (25.0, 121.5), 2: (25.0, 121.501), 3: (25.001, 121.501), 4: (25.001, 121.5), 9: (24.999, 121.5)}
        _, edges = read(build(osm(nodes, [([1, 2, 3, 4, 1], FOOT), ([1, 9], FOOT)])))
        self.assertGreater(sum(e[2] for e in edges) / 10, 4 * 100 + 100)  # the ring of 4 x ~100 m and the 111 m spur

    def test_crossing_no_is_left_out(self):
        nodes = {1: (25.0, 121.5), 2: (25.0, 121.501), 3: (25.0, 121.502)}
        crossing_no = {'highway': 'footway', 'footway': 'crossing', 'crossing': 'no'}
        _, edges = read(build(osm(nodes, [([1, 2], FOOT), ([2, 3], crossing_no)])))
        self.assertEqual(len(edges), 1)

    def test_down_escalator_is_one_way_the_way_it_runs(self):
        nodes = {1: (25.0, 121.5), 2: (25.0, 121.501), 3: (25.0, 121.502)}
        pos, edges = read(build(osm(nodes, [([1, 2], FOOT), ([2, 3], {'highway': 'footway', 'conveying': 'backward'})])))
        esc = [e for e in edges if e[3] & 0x80]
        self.assertEqual(len(esc), 1)
        self.assertEqual(pos[esc[0][0]][1], 121_502_000)  # runs from node 3 to node 2
        self.assertEqual(pos[esc[0][1]][1], 121_501_000)

    def test_long_segment_is_split(self):
        nodes = {1: (25.0, 121.4), 2: (25.0, 121.5)}  # one 10 km segment
        _, edges = read(build(osm(nodes, [([1, 2], {'highway': 'track'})])))
        self.assertGreaterEqual(len(edges), 2)
        self.assertAlmostEqual(sum(e[2] for e in edges) / 10, 10_085, delta=20)

    def test_build(self):
        b = build(OSM)
        magic, version, n, e, g, scale = struct.unpack_from('<4sIIIII', b)
        self.assertEqual((magic, version, scale), (b'TPWK', 1, 1_000_000))
        # footway 1-2-3 is one edge with node 2 as shape; the motorway and the private service road are left out
        self.assertEqual(n, 6)  # nodes 1, 3, 4, 5, 7, 9
        self.assertEqual(e, 6)
        self.assertEqual(g, 2)  # node 2 on the footway, node 6 on the crossing
        off = 64 + 2 * n * 4 + 2 * e * 4 + ((e * 2 + 3) & ~3)
        flags = sorted(b[off : off + e])
        # two footways 1, steps 2, crossing with signals (from its node) 5, residential with separate sidewalks 0x10, primary 10 (+ busy 0x40)
        self.assertEqual(flags, sorted([1, 1, 2, 5, 0x10, 10 | 0x40]))


if __name__ == '__main__':
    unittest.main()
