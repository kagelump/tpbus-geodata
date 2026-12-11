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


class WalkTest(unittest.TestCase):
    def test_build(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, 't.osm'), os.path.join(d, 't.bin')
            with open(src, 'w') as f:
                f.write(OSM)
            subprocess.run(
                [sys.executable, os.path.join(HERE, 'walk.py'), src, out, '--min-component-m', '10'], check=True, capture_output=True
            )
            b = open(out, 'rb').read()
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
