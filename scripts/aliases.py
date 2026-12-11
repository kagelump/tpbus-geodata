"""$WORK/poi.geojsonseq -> $WORK/aliases.tsv (osm id, key, alias) for the features reduce.py keeps as POIs, plus a census of
which name keys exist ($WORK/aliases.json)."""
import json, os, collections
W = os.environ.get("WORK", "work")
POI_KEYS = ("amenity","shop","tourism","leisure","office","craft","healthcare","historic","sport","emergency","public_transport","railway","aeroway","man_made","place","natural","landuse","building")
SKIP_VALUES = {("amenity","parking_space"),("amenity","bench"),("amenity","waste_basket"),("amenity","bicycle_parking"),("amenity","vending_machine"),
               ("emergency","fire_hydrant"),("leisure","pitch"),("amenity","parking_entrance"),("public_transport","platform"),("public_transport","stop_position")}
KEYS = ("name:en","alt_name","short_name","official_name","old_name","loc_name","name:zh","name:zh-Hant","name:zh-Hans","name:zh_pinyin",
        "name:zh-Latn-pinyin","name:nan","name:ja","name:ko","alt_name:en","official_name:en","short_name:en","brand","brand:en","brand:zh","operator","int_name")
n_poi = 0; has = collections.Counter(); extra_bytes = collections.Counter(); any_alias = 0
out = open(f"{W}/aliases.tsv", "w")
for line in open(f"{W}/poi.geojsonseq", "rb"):
    f = json.loads(line.lstrip(b"\x1e")); p = f.get("properties") or {}
    name = p.get("name") or p.get("name:zh") or p.get("name:zh-Hant")
    cat = next(((k, p[k]) for k in POI_KEYS if k in p), None)
    if not (name and cat and cat not in SKIP_VALUES and not (cat[0] == "building" and cat[1] in ("yes","house","residential","apartments"))): continue
    n_poi += 1; seen = {name}; got = False
    for k in KEYS:
        v = p.get(k)
        if not v: continue
        has[k] += 1
        for part in v.split(";"):
            part = part.strip()
            if part and part not in seen:
                seen.add(part); extra_bytes[k] += len(part.encode()) + 1; out.write(f"{f.get('id')}\t{k}\t{part}\n")
                if k not in ("name:en",): got = True
    any_alias += got
res = {"pois": n_poi, "withAnyAliasBesidesEn": any_alias, "keys": {k: {"pois": has[k], "share": round(has[k] / n_poi, 4), "newBytes": extra_bytes[k]} for k in KEYS}}
json.dump(res, open(f"{W}/aliases.json", "w"), indent=1, ensure_ascii=False)
print(json.dumps(res, ensure_ascii=False, indent=1))
