#!/usr/bin/env bash
# Rebuild the bundles from a Geofabrik Taiwan extract. Needs osmium-tool, python3, gzip, zstd, xz and node.
#   PBF=taiwan-261114.osm.pbf WORK=work scripts/build.sh
# Takes about an hour and 10 GB of scratch space in $WORK.
set -euo pipefail
: "${PBF:?set PBF to the .osm.pbf file}"
export PBF WORK=${WORK:-work}
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$WORK/pip"
osmium tags-filter -O -o "$WORK/poi.pbf" "$PBF" \
  nwr/amenity nwr/shop nwr/tourism nwr/leisure nwr/office nwr/craft nwr/healthcare nwr/historic nwr/sport nwr/emergency \
  nwr/public_transport nwr/railway=station,halt,subway_entrance,tram_stop nwr/aeroway=aerodrome,terminal nwr/man_made=lighthouse,tower \
  nwr/place nwr/building=train_station,school,university,hospital,temple,church \
  nwr/addr:housenumber nwr/natural=peak,beach,bay,cape,spring nwr/landuse=cemetery
osmium export -O -f geojsonseq --add-unique-id=type_id -o "$WORK/poi.geojsonseq" "$WORK/poi.pbf"
python3 "$here/reduce.py" "$WORK/poi.geojsonseq" "$WORK/records.jsonl"   # one point per POI, place and address
python3 "$here/counties.py"                                              # county of each, by OSM boundary
python3 "$here/bundle.py"                                                # regions x formats x encodings + manifest.json
