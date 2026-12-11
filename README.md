# tpbus-geodata

Points of interest and street addresses for Taiwan, from OpenStreetMap, packaged for offline search and geocoding in [Dabala! / 搭巴啦!](https://github.com/kagelump/tpbus-public). Split by county and city, plus one bundle for all of Taiwan.

**Experimental.** Every format and encoding is published while the route-planning feature works out what it needs; expect later releases to drop most of them.

The data is in the [releases](https://github.com/kagelump/tpbus-geodata/releases), not in the repository. This repository holds the scripts that build it.

## Licence and attribution

The data is © OpenStreetMap contributors, available under the [Open Database License (ODbL) 1.0](https://opendatacommons.org/licenses/odbl/1-0/). These bundles are a derivative database and are offered under the same licence. Anything that shows them must credit "© OpenStreetMap contributors". See [LICENSE.md](LICENSE.md).

## Release osm-20261114-v1

Built from Geofabrik's `taiwan-261114.osm.pbf` (OSM data as of 2026-11-14T21:20:41Z): 302,265 POIs and places, 5,241,030 addresses.

Download a file from `https://github.com/kagelump/tpbus-geodata/releases/download/osm-20261114-v1/<asset>`. Start with `manifest.json`, which lists every region's counts and every file's asset name, size and SHA-256. Assets are named `<REGION>.<file>`, e.g. `TPE.geocode.sqlite.br`.

The download URLs send no CORS headers, so a web page cannot fetch them directly; native HTTP clients can.

### Regions

`TPE` Taipei, `NWT` New Taipei, `KEE` Keelung, `TAO` Taoyuan, `HSZ` Hsinchu City, `HSQ` Hsinchu County, `MIA` Miaoli, `TXG` Taichung, `CHA` Changhua, `NAN` Nantou, `YUN` Yunlin, `CYI` Chiayi City, `CYQ` Chiayi County, `TNN` Tainan, `KHH` Kaohsiung, `PIF` Pingtung, `ILA` Yilan, `HUA` Hualien, `TTT` Taitung, `PEN` Penghu, `KIN` Kinmen, `LIE` Lienchiang, and `TW` for all of Taiwan.

A POI belongs to the county whose OSM boundary holds it. Where a boundary does not assemble from the extract (Kaohsiung's is incomplete in this one), it goes by its `addr:city`, else by the county of the nearest addresses; 208 POIs match none and are only in `TW`. An address belongs to its boundary county, else its `addr:city`.

### Files

Each region has three files, each also compressed as `.gz` (gzip -9), `.zst` (zstd -19 --long=27), `.br` (brotli 11) and `.xz` (xz -9).

| File | Contents |
| --- | --- |
| `pois.tar` | `cats.tsv`: one OSM tag (`key=value`) per line. `pois.tsv`: name, English name, category index, lat, lon, address text, OSM id. Self-contained. |
| `full.tar` | `streets.tsv`: city, district, street. `cats.tsv`. `doors.tsv`: for each street, a line `#<street index>\t<lat>\t<lon>` and its first house number, then `<number>\t<dlat>\t<dlon>`, offsets from the previous door. `pois.tsv`: name, English name, category, lat, lon, street index, house number, OSM id. |
| `geocode.sqlite` | Tables `street(id, city, district, name)`, `door(street, num, lat, lon)`, `cat(id, tag)`, `poi(id, name, en, cat, lat, lon, street, num, osm)`, `meta`. FTS5 trigram indexes `poi_fts` and `street_fts` (detail=none: search with `LIKE '%term%'`, 3 or more characters) and the index `poi_geo(lat, lon)`. |

Coordinates are integers: degrees × 100,000 (about 1 m). POIs are sorted by position, addresses by street and number.

Brotli sizes, in MB:

| Region | POIs | Addresses | `pois.tar` | `full.tar` | `geocode.sqlite` |
| --- | ---: | ---: | ---: | ---: | ---: |
| TPE | 48,492 | 256,018 | 0.8 | 1.7 | 3.8 |
| NWT | 41,408 | 466,271 | 0.7 | 2.3 | 4.4 |
| TXG | 36,306 | 732,142 | 0.6 | 3.1 | 5.6 |
| KHH | 22,700 | 758,274 | 0.4 | 2.8 | 5.1 |
| TW | 302,265 | 5,241,030 | 4.8 | 22.5 | 41.4 |

### Known gaps

- OSM has few addresses in Nantou (2,649), Yilan (1,453), Chiayi City (1,347) and Lienchiang (207). Their POIs are fine.
- A place mapped both as a node and as a building can appear twice.

## Building

```sh
PBF=taiwan-261114.osm.pbf WORK=work scripts/build.sh     # osmium-tool, python3, gzip, zstd, xz, node; about an hour, 10 GB in work/
python3 scripts/stage.py osm-20261114-v1                 # work/release/osm-20261114-v1: flat asset names + manifest.json
```
