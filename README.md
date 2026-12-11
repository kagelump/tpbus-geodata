# tpbus-geodata

Offline place and address data for Taiwan, packaged for search and geocoding in [Dabala! / 搭巴啦!](https://github.com/kagelump/tpbus-public). The data is in the [releases](https://github.com/kagelump/tpbus-geodata/releases); this repository holds the scripts that build it and the format docs.

**Experimental:** formats may still change between releases. Each release's `manifest.json` carries `schemaVersion`, and the address files carry their own schema number.

## Two layers, two licences

A release has two independent layers. They are built separately and never merged into one database: an app joins them at run time and must show **both** credits.

| Layer | Source | Licence | Credit to show |
| --- | --- | --- | --- |
| `osm` | OpenStreetMap (Geofabrik extract) | [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) | © OpenStreetMap contributors |
| `gov` | County governments' 門牌位置 (house-number position) open data, built without any OSM input | [政府資料開放授權條款 第1版 (OGDL-Taiwan-1.0)](https://data.gov.tw/license) | Each source's `attribution` text in `manifest.json` (agency, year, dataset, version and the licence sentence) |

See [LICENSE.md](LICENSE.md).

## Release v2-20261211 (current)

Download any file at `https://github.com/kagelump/tpbus-geodata/releases/download/v2-20261211/<asset>`. Start with `manifest.json`, which lists every asset with its layer, region, size and SHA-256, and gives per-layer sources, counts and attributions.

Assets are named `<layer>.<region>.<kind>.tar`, each raw and as `.br` (Brotli 11) and `.zst` (zstd 19). Regions are the 22 counties and cities, plus `TW` for all of Taiwan. The codes are `TPE NWT KEE TAO HSZ HSQ MIA TXG CHA NAN YUN CYI CYQ TNN KHH PIF ILA HUA TTT PEN KIN LIE`.

| Asset | Contents | `TW` size (br) |
| --- | --- | --- |
| `osm.<region>.addresses.tar` | Every known address, lossless: `streets.tsv` + `addresses.bin` ([addrpack](docs/addrpack.md)). `TW` has 5,231,514 addresses on 199,203 streets. | 10.4 MB (30.4 MB raw) |
| `osm.<region>.pois.tar` | `cats.tsv` and `pois.tsv`. 237,753 POIs and places, deduplicated, with aliases. | 4.6 MB |
| `osm.TW.admin.tar` | `gazetteer.tsv` (22 counties, 368 districts and townships, 7,777 villages) and `polygons-100m.txt` (county and district outlines simplified to 100 m). | 0.31 MB |
| `gov.TPE.addresses.tar` | Taipei, from 臺北市門牌位置數值資料 (2026-12-02): 255,363 addresses. | 0.52 MB |
| `gov.NWT.addresses.tar` | New Taipei, from 新北市門牌位置數值資料 (fetched 2026-12-11): 478,606 addresses. | 0.98 MB |
| `gov.NAN.addresses.tar` | Nantou, from 南投縣門牌座標資料 (115/10): 182,552 addresses. OSM has only about 2,600 there. | 0.43 MB |

For example, Taipei's own OSM files are 0.84 MB (POIs) and 0.54 MB (addresses) in Brotli.

### Address files (`*.addresses.tar`)

Specified in [docs/addrpack.md](docs/addrpack.md); [scripts/addrpack.py](scripts/addrpack.py) is the reference reader.

- **Lossless:** every house number known to the source, with its point to about 1 m. Formatting is normalized (`84號之1` → `84之1`).
- **Grouping:** addresses are grouped by street (lanes and alleys are part of the street name) and by the odd or even side of the street. That is the sequence to interpolate along for a number that is not in the file. Label such an estimate as approximate: measured error is a median of 1–3 m and a p95 of 22–60 m in cities, and much worse on sparse rural roads.
- **Gov layer:** the source files have one row per unit, i.e. per floor (Taipei has 1,159,286 rows). Floors and notes are dropped, keeping one point per house number.

### `pois.tsv`

One POI per line, sorted by position:

```
osm_id  name  name_en  category_index  lat  lon  address  aliases  aliases_en
```

- **`category_index`:** a line index into `cats.tsv`, which holds one OSM `key=value` per line.
- **Aliases:** `;`-separated:
  - `aliases`: `alt_name`, `short_name` (北車, 松菸, 台大…), `official_name`, `old_name`, `brand`, `name:zh*`, `name:nan`, pinyin;
  - `aliases_en`: English variants.
- **Duplicates:** two POIs with the same name (ignoring 台/臺 and spaces) and category within 50 m are merged. The one kept is the one with an address, else the node. The other's names become aliases. This merged 64,512 POIs, mostly an area mapped next to a node for the same place.
- **County:** each POI belongs to the county whose OSM boundary holds it. Where the boundary did not assemble, it goes by `addr:city`, else the county of the nearest addresses.

### `gazetteer.tsv` and `polygons-100m.txt`

`gazetteer.tsv` columns:

```
osm_relation  admin_level  region_code  parent_relation  name  name_en  alt_name  short_name  lat  lon  min_lat  min_lon  max_lat  max_lon
```

- **Levels:** 4 is a county or city, 7 or 8 a district or township, 9 a village (村里).
- **Points:** `lat lon` is a point inside the area.
- **Kaohsiung:** its county relation is incomplete in the extract, so its county is the union of its 37 districts.

`polygons-100m.txt` has a `#<relation>` line, then one line per ring. The first point of a ring is absolute (`lat,lon`); each later point is a delta from the previous one.

All coordinates are integers: degrees × 100,000.

### Known gaps

- **Thin OSM addresses:** Yilan (1,453), Chiayi City (1,347) and Lienchiang (207).
  - Chiayi City's open data (data.gov.tw 179401) could not be fetched from outside Taiwan.
  - Yilan publishes its addresses only through a map service with no licence stated.
  - Lienchiang publishes none.
- **Not used:** the tourism bureau's POI datasets, whose coordinates are described as taken mainly from Google.

## Release osm-20261114-v1

The first release: OSM only, with every format and encoding (`pois.tar`, `full.tar`, `geocode.sqlite`; raw, gz, zst, br, xz). Its assets are kept as they are. The scripts are in [scripts/v1/](scripts/v1/).

## Building

```sh
PBF=taiwan-261114.osm.pbf WORK=work scripts/build.sh v2-20261211
```

- **Needs:** osmium-tool, python3 with shapely and pyproj, zstd and node.
- **Steps:** [scripts/build.sh](scripts/build.sh) lists them. It runs the addrpack round-trip tests before staging the assets.
- **Publishing:** create a **draft** release, upload `work/release/<tag>/*`, check the names and sizes, then publish. Never replace the assets of a published tag.

The measurements that chose the v2 address format are in [bench/](bench/README.md).
