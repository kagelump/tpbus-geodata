"""Release v2: the OSM layer (ODbL) next to the government layer (OGDL, built by gov.py), staged as flat release assets.

Inputs in $WORK: pip/assigned.pkl (counties.py), aliases.tsv (aliases.py), admin/gazetteer.tsv and admin/admin-poly-100m.txt
(gazetteer.py), v2/gov/* and v2/gov-sources.json (gov.py build). Output: $WORK/release/<tag>/ with
  osm.<REGION>.addresses.tar   streets.tsv + addresses.bin (addrpack, docs/addrpack.md), every known address
  osm.<REGION>.pois.tar        cats.tsv + pois.tsv (deduplicated, with aliases)
  osm.TW.admin.tar             gazetteer.tsv + polygons-100m.txt
  gov.<REGION>.addresses.tar   streets.tsv + addresses.bin from the county's own 門牌 data
each raw and as .br and .zst, plus manifest.json.

    python3 scripts/v2.py v2-20261211
"""

from __future__ import annotations

import collections
import concurrent.futures as cf
import hashlib
import io
import json
import math
import os
import pickle
import shutil
import subprocess
import sys
import tarfile
import time

from addrpack import encode

W = os.environ.get('WORK', 'work')
HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA = 2
OSM = {
    'file': 'taiwan-261114.osm.pbf',
    'provider': 'Geofabrik',
    'osmTimestamp': '2026-11-14T21:20:41Z',
    'license': 'ODbL-1.0',
    'attribution': '© OpenStreetMap contributors',
}
NAMES = {
    'TPE': ('臺北市', 'Taipei City'), 'NWT': ('新北市', 'New Taipei City'), 'KEE': ('基隆市', 'Keelung City'),
    'TAO': ('桃園市', 'Taoyuan City'), 'HSZ': ('新竹市', 'Hsinchu City'), 'HSQ': ('新竹縣', 'Hsinchu County'),
    'MIA': ('苗栗縣', 'Miaoli County'), 'TXG': ('臺中市', 'Taichung City'), 'CHA': ('彰化縣', 'Changhua County'),
    'NAN': ('南投縣', 'Nantou County'), 'YUN': ('雲林縣', 'Yunlin County'), 'CYI': ('嘉義市', 'Chiayi City'),
    'CYQ': ('嘉義縣', 'Chiayi County'), 'TNN': ('臺南市', 'Tainan City'), 'KHH': ('高雄市', 'Kaohsiung City'),
    'PIF': ('屏東縣', 'Pingtung County'), 'ILA': ('宜蘭縣', 'Yilan County'), 'HUA': ('花蓮縣', 'Hualien County'),
    'TTT': ('臺東縣', 'Taitung County'), 'PEN': ('澎湖縣', 'Penghu County'), 'KIN': ('金門縣', 'Kinmen County'),
    'LIE': ('連江縣', 'Lienchiang County'), 'TW': ('臺灣', 'All of Taiwan'),
}
CITY2CODE = {zh: c for c, (zh, _en) in NAMES.items() if c != 'TW'}
ALIAS_ZH = {'alt_name', 'short_name', 'official_name', 'old_name', 'loc_name', 'name:zh', 'name:zh-Hant', 'brand', 'brand:zh', 'name:nan',
            'name:zh-Latn-pinyin', 'name:zh_pinyin'}
ALIAS_EN = {'alt_name:en', 'official_name:en', 'short_name:en', 'brand:en', 'int_name'}
DEDUP_M = 50


def tsv(rows) -> bytes:
    return ''.join('\t'.join('' if v is None else str(v) for v in r) + '\n' for r in rows).encode()


def tar(path: str, members: list[tuple[str, bytes]]) -> None:
    with tarfile.open(path, 'w', format=tarfile.PAX_FORMAT) as t:
        for name, data in members:
            ti = tarfile.TarInfo(name)
            ti.size, ti.mtime, ti.mode = len(data), 0, 0o644
            t.addfile(ti, io.BytesIO(data))


def norm(s: str) -> str:
    return s.replace('臺', '台').replace(' ', '').lower()


def load_osm():
    d = pickle.load(open(f'{W}/pip/assigned.pkl', 'rb'))
    pois, doors, keys = d['pois'], d['doors'], d['door_keys']
    door_county = [c or CITY2CODE.get(k[0]) for c, k in zip(d['door_county'], keys)]
    # POIs: boundary county, else addr:city, else the county most common among addresses within about 3 km
    grid = {}
    for k, c in zip(keys, door_county):
        if c:
            la, lo = doors[k]
            grid.setdefault((la // 1000, lo // 1000), collections.Counter())[c] += 1

    def nearest(la, lo):
        for r in (0, 1, 2):
            cnt = collections.Counter()
            for i in range(-r, r + 1):
                for j in range(-r, r + 1):
                    cnt.update(grid.get((la // 1000 + i, lo // 1000 + j), {}))
            if cnt:
                return cnt.most_common(1)[0][0]
        return None

    poi_county = []
    for p, c in zip(pois, d['poi_county']):
        poi_county.append(c or CITY2CODE.get(p['addr'][0]) or nearest(p['lat'], p['lon']))
    return pois, poi_county, doors, keys, door_county


def add_aliases(pois) -> dict:
    by_id = collections.defaultdict(lambda: ([], []))
    with open(f'{W}/aliases.tsv') as f:
        for line in f:
            oid, key, val = line.rstrip('\n').split('\t')
            if key in ALIAS_ZH:
                by_id[oid][0].append(val)
            elif key in ALIAS_EN:
                by_id[oid][1].append(val)
    n = 0
    for p in pois:
        zh, en = by_id.get(p['id'], ([], []))
        p['az'] = [a for a in dict.fromkeys(zh) if a != p['n']]
        p['ae'] = [a for a in dict.fromkeys(en) if a != p['en']]
        n += bool(p['az'] or p['ae'])
    return {'poisWithAliases': n}


def dedup(pois, county):
    """Same normalized name + same category within 50 m: keep the one with an address, else a node, else the first; the dropped
    one's aliases move to the kept one."""
    cells = collections.defaultdict(list)
    order = sorted(range(len(pois)), key=lambda i: (not pois[i]['addr'][2], pois[i]['id'][0] != 'n', i))
    keep, dropped = [], 0
    for i in order:
        p = pois[i]
        key = (norm(p['n']), p['c'])
        cx, cy = p['lat'] // 50, p['lon'] // 50
        hit = None
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in cells.get((key, cx + dx, cy + dy), ()):
                    q = pois[j]
                    if math.hypot((p['lat'] - q['lat']) * 1.113, (p['lon'] - q['lon']) * 1.01) <= DEDUP_M:
                        hit = j
                        break
                if hit is not None:
                    break
            if hit is not None:
                break
        if hit is None:
            cells[(key, cx, cy)].append(i)
            keep.append(i)
        else:
            q = pois[hit]
            q['az'] = list(dict.fromkeys(q['az'] + [a for a in [p['n'], *p['az']] if a != q['n']]))
            q['ae'] = list(dict.fromkeys(q['ae'] + [a for a in [p['en'], *p['ae']] if a and a != q['en']]))
            dropped += 1
    keep.sort()
    return [pois[i] for i in keep], [county[i] for i in keep], dropped


def build_osm(out: str) -> dict:
    pois, poi_county, doors, keys, door_county = load_osm()
    stats = {'poisBefore': len(pois), **add_aliases(pois)}
    pois, poi_county, stats['duplicatesDropped'] = dedup(pois, poi_county)
    stats['pois'] = len(pois)
    print('osm:', stats, flush=True)
    regions = {}
    for code in NAMES:
        ps = [p for p, c in zip(pois, poi_county) if code == 'TW' or c == code]
        ks = [k for k, c in zip(keys, door_county) if code == 'TW' or c == code]
        streets = sorted({k[:3] for k in ks})
        sid = {s: i for i, s in enumerate(streets)}
        blob, astats = encode([(sid[k[:3]], k[3], *doors[k]) for k in ks], len(streets), {'layer': 'osm', 'region': code})
        tar(f'{out}/osm.{code}.addresses.tar', [('streets.tsv', tsv(streets)), ('addresses.bin', blob)])
        cats = sorted({p['c'] for p in ps})
        cid = {c: i for i, c in enumerate(cats)}
        rows = [
            (p['id'], p['n'], p['en'], cid[p['c']], p['lat'], p['lon'],
             ''.join(p['addr']) + (p['num'] + '號' if p['num'] else ''), ';'.join(p['az']), ';'.join(p['ae']))
            for p in sorted(ps, key=lambda p: (p['lat'], p['lon']))
        ]
        tar(f'{out}/osm.{code}.pois.tar', [('cats.tsv', tsv((c,) for c in cats)), ('pois.tsv', tsv(rows))])
        regions[code] = {'pois': len(ps), 'streets': len(streets), **{k: astats[k] for k in ('doors', 'irregular', 'duplicatesDropped')}}
    tar(f'{out}/osm.TW.admin.tar', [('gazetteer.tsv', open(f'{W}/admin/gazetteer.tsv', 'rb').read()),
                                     ('polygons-100m.txt', open(f'{W}/admin/admin-poly-100m.txt', 'rb').read())])
    gaz = collections.Counter(line.split('\t')[1] for line in open(f'{W}/admin/gazetteer.tsv'))
    return {'stats': stats, 'regions': regions, 'admin': {'counties': gaz['4'], 'districts': gaz['7'] + gaz['8'], 'villages': gaz['9']}}


def build_gov(out: str) -> dict:
    meta = json.load(open(f'{W}/v2/gov-sources.json'))
    for code in meta['sources']:
        d = f'{W}/v2/gov/{code}'
        tar(f'{out}/gov.{code}.addresses.tar', [('streets.tsv', open(f'{d}/streets.tsv', 'rb').read()),
                                                 ('addresses.bin', open(f'{d}/addresses.bin', 'rb').read())])
    return meta


ENC = {
    '.zst': ['zstd', '-19', '--long=27', '-q', '-c'],
    '.br': ['node', os.path.join(HERE, 'brotli.js')],
}


def encode_file(path: str, ext: str) -> None:
    with open(path, 'rb') as src, open(path + ext + '.tmp', 'wb') as dst:
        subprocess.run(ENC[ext], stdin=src, stdout=dst, check=True)
    os.replace(path + ext + '.tmp', path + ext)


def sha(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def main(tag: str) -> None:
    out = f'{W}/release/{tag}'
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    t0 = time.time()
    osm = build_osm(out)
    gov = build_gov(out)
    print('built', round(time.time() - t0), 's', flush=True)
    raws = sorted(os.listdir(out), key=lambda f: -os.path.getsize(f'{out}/{f}'))
    with cf.ThreadPoolExecutor(6) as ex:
        list(ex.map(lambda j: encode_file(*j), [(f'{out}/{f}', e) for f in raws for e in ENC]))
    print('encoded', round(time.time() - t0), 's', flush=True)
    files = {}
    for f in sorted(os.listdir(out)):
        layer, region, kind = f.split('.')[:3]
        files[f] = {'layer': layer, 'region': region, 'kind': kind, 'encoding': f.split('.tar')[1].lstrip('.') or 'none',
                    'bytes': os.path.getsize(f'{out}/{f}'), 'sha256': sha(f'{out}/{f}')}
    repo = 'kagelump/tpbus-geodata'
    manifest = {
        'schemaVersion': SCHEMA,
        'addrpackSchema': 1,
        'release': {'repo': repo, 'tag': tag, 'baseUrl': f'https://github.com/{repo}/releases/download/{tag}/'},
        'built': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'layers': {
            'osm': {**OSM, 'regions': {c: {'name': NAMES[c][0], 'nameEn': NAMES[c][1], **r} for c, r in osm['regions'].items()},
                    'pois': osm['stats'], 'admin': osm['admin']},
            'gov': {'license': 'OGDL-Taiwan-1.0', 'licenseUrl': 'https://data.gov.tw/license',
                    'note': 'Built from each county government file alone, without OpenStreetMap data. Show each source attribution.',
                    **gov},
        },
        'files': files,
    }
    json.dump(manifest, open(f'{out}/manifest.json', 'w'), ensure_ascii=False, indent=1)
    print('done', len(files), 'files', round(sum(v['bytes'] for v in files.values()) / 1e6), 'MB', round(time.time() - t0), 's')


if __name__ == '__main__':
    main(sys.argv[1])
