"""addrpack: a compact, lossless file of street addresses (house numbers with coordinates). Spec: docs/addrpack.md.

    from addrpack import encode, decode, canonical
    blob, stats = encode(doors, len(streets))   # doors: (street_index, number as written, lat5, lon5); streets.tsv holds the streets
    header, doors2 = decode(blob)              # doors2: (street_index, canonical number, lat5, lon5)

House numbers are normalised to a canonical form (canonical()): the address identity is lossless, its formatting is not
(84號之1, 84之1 and 84-1 are all 84之1). Numbers that are not one house number (76;78, 190 192) are kept verbatim.
Coordinates are integers in degrees x 1e5.
"""

from __future__ import annotations

import json
import re

MAGIC = b'TPAD'
SCHEMA = 1
PREFIXES = ('', '臨', '建')
FULLWIDTH = str.maketrans('０１２３４５６７８９－', '0123456789-')
NUM = re.compile(r'(臨|建)?(\d+)號?(?:(?:之|-)(\d+))?號?')


def canonical(number: str) -> tuple[int, int, int] | None:
    """(prefix index, base, sub) for a single house number, else None."""
    m = NUM.fullmatch(number.strip().translate(FULLWIDTH))
    if not m:
        return None
    return PREFIXES.index(m.group(1) or ''), int(m.group(2)), int(m.group(3) or 0)


def number_text(prefix: int, base: int, sub: int) -> str:
    return f'{PREFIXES[prefix]}{base}' + (f'之{sub}' if sub else '')


def _varint(n: int, out: bytearray) -> None:
    if n < 0:
        raise ValueError(n)
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return


def _zz(n: int) -> int:
    return n * 2 if n >= 0 else -n * 2 - 1


def _unzz(n: int) -> int:
    return n >> 1 if not n & 1 else -((n + 1) >> 1)


class _Reader:
    def __init__(self, buf: bytes, pos: int):
        self.buf, self.pos = buf, pos

    def varint(self) -> int:
        n = shift = 0
        while True:
            b = self.buf[self.pos]
            self.pos += 1
            n |= (b & 0x7F) << shift
            if not b & 0x80:
                return n
            shift += 7

    def take(self, n: int) -> bytes:
        b = self.buf[self.pos : self.pos + n]
        self.pos += n
        return b


def encode(doors: list[tuple[int, str, int, int]], n_streets: int, meta: dict | None = None) -> tuple[bytes, dict]:
    """doors: (street_index, number as written, lat5, lon5). Returns (blob, stats). Duplicate identities keep the first."""
    groups: dict[tuple[int, int, int], dict[tuple[int, int], tuple[int, int]]] = {}
    irregular: dict[tuple[int, str], tuple[int, int]] = {}
    dups = 0
    for s, number, lat, lon in doors:
        c = canonical(number)
        if c is None:
            key = (s, number.strip())
            if key in irregular:
                dups += 1
            else:
                irregular[key] = (lat, lon)
            continue
        p, base, sub = c
        g = groups.setdefault((s, p, base % 2), {})
        if (base, sub) in g:
            dups += 1
        else:
            g[(base, sub)] = (lat, lon)
    out = bytearray()
    plat = plon = 0
    ps = 0
    for s, p, parity in sorted(groups):
        g = groups[(s, p, parity)]
        _varint(s - ps, out)
        ps = s
        _varint(p * 2 + parity, out)
        _varint(len(g), out)
        pb = parity  # bases in a group share its parity: store (base - previous) / 2
        for (base, sub), (lat, lon) in sorted(g.items()):
            _varint((base - pb) // 2, out)
            pb = base
            _varint(sub, out)
            _varint(_zz(lat - plat), out)
            _varint(_zz(lon - plon), out)
            plat, plon = lat, lon
    body_groups = bytes(out)
    out = bytearray()
    ps = 0
    for (s, text), (lat, lon) in sorted(irregular.items()):
        _varint(s - ps, out)
        ps = s
        t = text.encode()
        _varint(len(t), out)
        out += t
        _varint(_zz(lat - plat), out)
        _varint(_zz(lon - plon), out)
        plat, plon = lat, lon
    stats = {
        'doors': sum(len(g) for g in groups.values()),
        'irregular': len(irregular),
        'groups': len(groups),
        'duplicatesDropped': dups,
    }
    header = {'schema': SCHEMA, 'coordScale': 100000, 'streets': n_streets, **stats, **(meta or {})}
    h = json.dumps(header, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()
    # the irregular section follows the groups; the header's counts tell the reader where one ends
    return MAGIC + bytes([SCHEMA]) + len(h).to_bytes(4, 'little') + h + body_groups + bytes(out), stats


def decode(blob: bytes) -> tuple[dict, list[tuple[int, str, int, int]]]:
    """Returns (header, doors) with doors as (street_index, canonical or verbatim number, lat5, lon5), in file order."""
    if blob[:4] != MAGIC:
        raise ValueError('not an addrpack file')
    if blob[4] != SCHEMA:
        raise ValueError(f'addrpack schema {blob[4]}, this reader knows {SCHEMA}')
    hl = int.from_bytes(blob[5:9], 'little')
    header = json.loads(blob[9 : 9 + hl])
    r = _Reader(blob, 9 + hl)
    doors = []
    plat = plon = 0
    s = 0
    for _ in range(header['groups']):
        s += r.varint()
        pp = r.varint()
        p, parity = pp >> 1, pp & 1
        pb = parity
        for _ in range(r.varint()):
            base = pb + 2 * r.varint()
            pb = base
            sub = r.varint()
            plat += _unzz(r.varint())
            plon += _unzz(r.varint())
            doors.append((s, number_text(p, base, sub), plat, plon))
    s = 0
    for _ in range(header['irregular']):
        s += r.varint()
        text = r.take(r.varint()).decode()
        plat += _unzz(r.varint())
        plon += _unzz(r.varint())
        doors.append((s, text, plat, plon))
    if r.pos != len(blob):
        raise ValueError(f'{len(blob) - r.pos} trailing bytes')
    return header, doors
