import os
import pickle
import unittest

from addrpack import canonical, decode, encode, number_text


class Canonical(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(canonical('84號之1'), (0, 84, 1))
        self.assertEqual(canonical('84之1'), (0, 84, 1))
        self.assertEqual(canonical('84-1'), (0, 84, 1))
        self.assertEqual(canonical('９１號'), (0, 91, 0))
        self.assertEqual(canonical('臨3之2'), (1, 3, 2))
        self.assertEqual(canonical('建12'), (2, 12, 0))
        self.assertIsNone(canonical('76;78'))
        self.assertIsNone(canonical('190 192'))
        self.assertEqual(number_text(1, 3, 2), '臨3之2')


class RoundTrip(unittest.TestCase):
    def check(self, doors, n_streets):
        blob, stats = encode(doors, n_streets, {'region': 'x'})
        header, out = decode(blob)
        self.assertEqual(header['region'], 'x')
        want = {}
        for s, num, lat, lon in doors:
            c = canonical(num)
            key = (s, number_text(*c)) if c else (s, num.strip())
            want.setdefault(key, (lat, lon))  # the first of duplicate identities is kept
        self.assertEqual({(s, n): (la, lo) for s, n, la, lo in out}, want)
        self.assertEqual(len(out), len(want))
        self.assertEqual(stats['doors'] + stats['irregular'], len(want))
        return blob

    def test_small(self):
        doors = [
            (0, '1', 2504000, 12150000), (0, '3', 2504010, 12150003), (0, '2', 2503990, 12149990), (0, '3之1', 2504011, 12150004),
            (0, '84號之1', 1, -5), (0, '84-1', 9, 9), (2, '臨5', 2200000, 12000000), (2, '76;78', 2200001, 12000001), (2, '1', 0, 0),
        ]
        self.check(doors, 3)

    def test_empty(self):
        self.check([], 0)

    @unittest.skipUnless(os.path.exists('/tmp/poi/bench/KIN.in.pkl'), 'county inputs not built')
    def test_every_county(self):  # the release gate: every county's doors round-trip
        for f in sorted(os.listdir('/tmp/poi/bench')):
            if not f.endswith('.in.pkl'):
                continue
            rows = pickle.load(open(f'/tmp/poi/bench/{f}', 'rb'))
            streets = sorted({k[:3] for k, _ in rows})
            sid = {s: i for i, s in enumerate(streets)}
            with self.subTest(county=f[:3]):
                self.check([(sid[k[:3]], k[3], la, lo) for k, (la, lo) in rows], len(streets))


if __name__ == '__main__':
    unittest.main()
