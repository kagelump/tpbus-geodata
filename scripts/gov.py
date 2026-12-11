"""Government address layer: county 門牌位置 open data -> $WORK/v2/gov/<REGION>/{streets.tsv, addresses.bin} + gov-sources.json.

Built from the government files alone (no OpenStreetMap input), so the layer stays under the Taiwan Open Government Data
License v1.0 (OGDL), separate from the ODbL OSM layer. Downloads land in $WORK/gov/ (python3 scripts/gov.py fetch), then
python3 scripts/gov.py build.

Each row of the source files is a unit (a floor of a building); rows are reduced to house numbers by dropping the floor part
(二樓, 二樓之1, 地下一層, ...) and notes in brackets, and duplicates keep the first row's point. Coordinates are TWD97 TM2
(EPSG:3826), converted to WGS84 and rounded to 1e-5 degrees.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from addrpack import FULLWIDTH, encode

W = os.environ.get('WORK', 'work')
UA = 'Mozilla/5.0 (tpbus-geodata build)'
LICENSE = '此開放資料依政府資料開放授權條款 (Open Government Data License) 進行公眾釋出，使用者於遵守本條款各項規定之前提下，得利用之。政府資料開放授權條款：https://data.gov.tw/license'
SOURCES = {
    'TPE': {
        'city': '臺北市',
        'agency': '臺北市政府民政局',
        'title': '臺北市門牌位置數值資料',
        'dataset': 'https://data.gov.tw/dataset/155472',
        'url': 'https://data.taipei/api/dataset/b7c8e724-1e98-45ee-a0bd-f3840623ed97/resource/ce76ca0c-7f94-4935-ab47-1d2a41ca2abb/download',
        'cols': ('鄉鎮市區代碼', '街路段', '地區', '巷', '弄', '號', '橫座標', '縱座標'),
        'towns': 'A',
    },
    'NWT': {
        'city': '新北市',
        'agency': '新北市政府民政局',
        'title': '新北市門牌位置數值資料',
        'dataset': 'https://data.gov.tw/dataset/168887',
        'url': 'https://data.ntpc.gov.tw/api/datasets/d7b568ab-3819-40c8-a6e7-a6b199443101/csv/file',
        'cols': ('areacode', 'street、road、section', 'area', 'lane', 'alley', 'number', 'x_3826', 'y_3826'),
        'towns': 'F',
    },
    'NAN': {
        'city': '南投縣',
        'agency': '南投縣政府',
        'title': '南投縣門牌座標資料',
        'dataset': 'https://data.gov.tw/dataset/179397',
        'url': 'https://data.nantou.gov.tw/dataset/972b2e28-815d-4a08-897f-6c8bb8e07e29/resource/fac7adf9-08d4-4a91-b2e8-fe4d50f191db/download/11510utf8.csv',
        'cols': ('鄉鎮市區', '街或路段', '地區', '巷', '弄', '號', '橫座標', '縱座標'),
        'towns': None,
        'version': '11510',  # the file is 11510utf8.csv: ROC 115/10, i.e. 2026-10
    },
}
TOWNS = {
    'title': '代碼服務-鄉鎮市區清單(戶政), 內政部國土測繪中心',
    'dataset': 'https://data.gov.tw/dataset/102011',
    'url': 'https://api.nlsc.gov.tw/other/ListTown1/{}',
}
HOUSE = re.compile(r'^(.*?號(?:之\d+)?)')


def house_number(raw: str) -> str:
    """The house-number part of a unit's 號 field: '91號二樓' -> '91號', '2號之4二樓' -> '2號之4', '28號之1' -> '28號之1'."""
    n = re.sub(r'（.*?）|\(.*?\)', '', raw.translate(FULLWIDTH)).strip().rstrip('．.')
    m = HOUSE.match(n)
    return m.group(1) if m else n


def sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def fetch() -> None:
    os.makedirs(f'{W}/gov', exist_ok=True)
    got = {}
    for code, s in SOURCES.items():
        path = f'{W}/gov/{code}.csv'
        hdr = subprocess.run(
            ['curl', '-sSfL', '-A', UA, '-D', '-', '-o', path, s['url']], check=True, capture_output=True, text=True
        ).stdout
        name = re.findall(r"filename\*=UTF-8''([^;\r\n]+)", hdr)
        got[code] = {'fetched': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'), 'fileName': name[-1] if name else None}
    for letter in {s['towns'] for s in SOURCES.values() if s['towns']}:
        subprocess.run(['curl', '-sSfL', '-A', UA, '-o', f'{W}/gov/towns-{letter}.xml', TOWNS['url'].format(letter)], check=True)
    json.dump(got, open(f'{W}/gov/fetched.json', 'w'), ensure_ascii=False, indent=1)


def build() -> dict:
    from pyproj import Transformer  # only the build needs it

    tm2 = Transformer.from_crs(3826, 4326, always_xy=True)
    fetched = json.load(open(f'{W}/gov/fetched.json'))
    out = {}
    for code, s in SOURCES.items():
        towns = {}
        if s['towns']:
            xml = f'{W}/gov/towns-{s["towns"]}.xml'
            towns = {t.findtext('towncode'): t.findtext('townname') for t in ET.parse(xml).getroot()}
        c_town, c_street, c_area, c_lane, c_alley, c_num, c_x, c_y = s['cols']
        rows = no_coords = 0
        doors = []
        points = set()
        with open(f'{W}/gov/{code}.csv', encoding='utf-8-sig', newline='') as f:
            for r in csv.DictReader(f):
                rows += 1
                if not (r[c_x].strip() and r[c_y].strip()):
                    no_coords += 1
                    continue
                district = towns[r[c_town]] if towns else r[c_town]
                street = ((r[c_street] or r[c_area]) + r[c_lane] + r[c_alley]).translate(FULLWIDTH).strip()
                lon, lat = tm2.transform(float(r[c_x]), float(r[c_y]))
                lat5, lon5 = round(lat * 1e5), round(lon * 1e5)
                doors.append(((s['city'], district, street), house_number(r[c_num]), lat5, lon5))
                points.add((lat5, lon5))
        streets = sorted({d[0] for d in doors})
        sid = {x: i for i, x in enumerate(streets)}
        meta = {'layer': 'gov', 'region': code, 'source': s['title']}
        blob, stats = encode([(sid[st], n, la, lo) for st, n, la, lo in doors], len(streets), meta)
        d = f'{W}/v2/gov/{code}'
        os.makedirs(d, exist_ok=True)
        open(f'{d}/addresses.bin', 'wb').write(blob)
        with open(f'{d}/streets.tsv', 'w') as f:
            f.writelines('\t'.join(x) + '\n' for x in streets)
        file_date = re.findall(r'_(\d{8})\.', fetched[code]['fileName'] or '')
        out[code] = {
            'agency': s['agency'],
            'title': s['title'],
            'dataset': s['dataset'],
            'url': s['url'],
            'fetched': fetched[code]['fetched'],
            'fileDate': file_date[0] if file_date else None,
            'sha256': sha256(f'{W}/gov/{code}.csv'),
            'rows': rows,
            'rowsWithoutCoordinates': no_coords,
            'uniquePoints': len(points),
            'streets': len(streets),
            **stats,
            # the OGDL annex form: <provider> <year> <title> <version>
            'attribution': f'{s["agency"]} {fetched[code]["fetched"][:4]} {s["title"]} '
            + (file_date[0] if file_date else s.get('version') or f'(下載於 {fetched[code]["fetched"][:10]})')
            + '。'
            + LICENSE,
            'license': 'OGDL-Taiwan-1.0',
        }
        print(code, out[code]['rows'], 'rows ->', stats['doors'] + stats['irregular'], 'addresses,', len(points), 'points', flush=True)
    towns_used = {
        s['towns']: {'url': TOWNS['url'].format(s['towns']), 'sha256': sha256(f'{W}/gov/towns-{s["towns"]}.xml')}
        for s in SOURCES.values()
        if s['towns']
    }
    meta = {'sources': out, 'districtNames': {**TOWNS, 'files': towns_used}}
    json.dump(meta, open(f'{W}/v2/gov-sources.json', 'w'), ensure_ascii=False, indent=1)
    return meta


if __name__ == '__main__':
    {'fetch': fetch, 'build': build}[sys.argv[1]]()
