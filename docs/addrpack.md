# addrpack: compact address file (schema 1)

An `addresses.tar` holds two files:

- `streets.tsv`: one street per line, `city\tdistrict\tstreet`. The street name includes the lane (巷) and alley (弄), e.g. `中正路514巷`. A line's 0-based index is its street index.
- `addresses.bin`: every known house number with its coordinates, in the layout below.

The reference encoder and decoder are [`scripts/addrpack.py`](../scripts/addrpack.py). The release gate is a round-trip test over every county ([`scripts/test_addrpack.py`](../scripts/test_addrpack.py)).

## What is lossless

- **Identity is lossless:** which house numbers exist on which street.
- **Formatting is normalized:** `84號之1`, `84之1` and `84-1` are all stored as `84之1`, and full-width digits become ASCII. Two source records with the same normalized identity keep the first one's point.
- **Coordinates** are integers: degrees × 100,000 (about 1 m), rounded from the source.

## Layout

All integers are unsigned LEB128 varints unless noted. `zz(n)` is the zigzag mapping (`0, -1, 1, -2…` → `0, 1, 2, 3…`).

```
magic     "TPAD"                      4 bytes
schema    u8 = 1
hlen      u32 little-endian
header    hlen bytes of UTF-8 JSON
groups    header.groups times:
            street index delta        varint  (from the previous group's street index; the first is from 0)
            prefix*2 + parity         varint  (prefix 0 none, 1 臨, 2 建; parity = base % 2)
            count                     varint
            count times, ordered by (base, sub):
              (base - previous base) / 2   varint  (the previous base starts at the group's parity)
              sub                          varint  (the N of 之N; 0 for none)
              zz(lat - previous lat)       varint
              zz(lon - previous lon)       varint
irregular header.irregular times, ordered by (street index, text):
            street index delta        varint  (restarts from 0 for this section)
            byte length, then UTF-8 text      (the number as written, e.g. "76;78", "65之10之1號")
            zz(lat - previous lat)    varint
            zz(lon - previous lon)    varint
```

- **Running coordinates:** the previous lat/lon carries across the whole file, groups and irregular entries alike, and starts at 0.
- **Groups:** a house number `base` (with prefix and sub) belongs to the group (street, prefix, base parity). The odd and even sides of a street are separate sequences, which keeps the deltas small and is the sequence to interpolate along for numbers that are not in the file.
- **Header JSON keys:** `schema`, `coordScale` (100000), `streets`, `groups`, `doors` (entries in groups), `irregular`, `duplicatesDropped`, and `layer`/`region`/`source`. A reader must reject a `schema` it does not know.
- **End:** no bytes follow the irregular section.

## Reading a number back

`number = prefix + base + ("之" + sub if sub else "")`, e.g. `臨3之2`. The full address is `city + district + street + number + "號"`.

## Estimating a number that is not in the file

This is the reader's job, not part of the format: use the same group, interpolate linearly by `base` between its neighbours, and label the result approximate. Measured leave-one-out error is a median of 1–3 m and a p95 of 22–60 m in the cities, and much worse on sparse rural roads, so cap the gap allowed.
