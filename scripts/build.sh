#!/usr/bin/env bash
# Rebuild a release from a Geofabrik Taiwan extract and the county 門牌 files.
#   PBF=taiwan-261114.osm.pbf WORK=work scripts/build.sh v2-20261211
# Needs osmium-tool, python3 (with shapely and pyproj for gazetteer.py and gov.py), zstd and node.
# Takes about an hour and 15 GB of scratch space in $WORK.
set -euo pipefail
: "${PBF:?set PBF to the .osm.pbf file}"
TAG=${1:?usage: build.sh <tag>}
export PBF WORK=${WORK:-work}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK/pip" "$WORK/admin"
# OSM layer
osmium tags-filter -O -o "$WORK/poi.pbf" "$PBF" \
  nwr/amenity nwr/shop nwr/tourism nwr/leisure nwr/office nwr/craft nwr/healthcare nwr/historic nwr/sport nwr/emergency \
  nwr/public_transport nwr/railway=station,halt,subway_entrance,tram_stop nwr/aeroway=aerodrome,terminal nwr/man_made=lighthouse,tower \
  nwr/place nwr/building=train_station,school,university,hospital,temple,church \
  nwr/addr:housenumber nwr/natural=peak,beach,bay,cape,spring nwr/landuse=cemetery
osmium export -O -f geojsonseq --add-unique-id=type_id -o "$WORK/poi.geojsonseq" "$WORK/poi.pbf"
python3 "$here/reduce.py" "$WORK/poi.geojsonseq" "$WORK/records.jsonl"   # one point per POI, place and address
python3 "$here/aliases.py"                                               # alternative names per OSM object
python3 "$here/counties.py"                                              # county of each, by OSM boundary
osmium tags-filter -O -o "$WORK/admin/admin-all.pbf" "$PBF" r/boundary=administrative
osmium tags-filter -O -o "$WORK/admin/admin-lv.pbf" "$WORK/admin/admin-all.pbf" r/admin_level=4,7,8,9
osmium export -O -f geojsonseq --geometry-types=polygon -a type,id -o "$WORK/admin/admin.geojsonseq" "$WORK/admin/admin-lv.pbf"
python3 "$here/gazetteer.py"                                             # counties, districts, villages, simplified polygons
# government layer (no OSM input)
python3 "$here/gov.py" fetch
python3 "$here/gov.py" build
# release assets
python3 -m unittest discover -s "$here" -p 'test_*.py'
python3 "$here/v2.py" "$TAG"
