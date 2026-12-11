"""poi.geojsonseq (osmium export) -> records.jsonl: one point per named POI / place, and per address-tagged object."""
import json, sys
POI_KEYS = ("amenity","shop","tourism","leisure","office","craft","healthcare","historic","sport","emergency","public_transport","railway","aeroway","man_made","place","natural","landuse","building")
SKIP_VALUES = {("amenity","parking_space"),("amenity","bench"),("amenity","waste_basket"),("amenity","bicycle_parking"),("amenity","vending_machine"),
               ("emergency","fire_hydrant"),("leisure","pitch"),("amenity","parking_entrance"),("public_transport","platform"),("public_transport","stop_position")}
def centroid(g):
    t, c = g["type"], g["coordinates"]
    if t == "Point": return c
    pts = []
    def walk(x, depth):
        if depth == 0: pts.append(x); return
        for y in x: walk(y, depth - 1)
    if t == "LineString": pts = c
    elif t == "Polygon": pts = c[0]
    elif t == "MultiLineString": walk(c, 2)
    elif t == "MultiPolygon": [pts.extend(p[0]) for p in c]
    if not pts: return None
    return [sum(p[0] for p in pts)/len(pts), sum(p[1] for p in pts)/len(pts)]
stats = {}
out = open(sys.argv[2], "w")
for line in open(sys.argv[1], "rb"):
    f = json.loads(line.lstrip(b"\x1e"))
    p = f.get("properties") or {}
    name = p.get("name") or p.get("name:zh") or p.get("name:zh-Hant")
    cat = next(((k, p[k]) for k in POI_KEYS if k in p), None)
    is_addr = "addr:housenumber" in p or "addr:full" in p
    is_poi = bool(name) and cat is not None and cat not in SKIP_VALUES and not (cat[0] == "building" and cat[1] in ("yes","house","residential","apartments"))
    if cat and cat[0] in ("landuse","natural","man_made","building") and not name: is_poi = False
    if not (is_poi or is_addr): continue
    c = centroid(f["geometry"])
    if not c: continue
    kind = "poi" if is_poi else "addr"
    if is_poi and cat[0] == "place": kind = "place"
    r = {"k": kind, "lon": round(c[0], 6), "lat": round(c[1], 6), "id": f.get("id")}
    if name: r["n"] = name
    if p.get("name:en"): r["en"] = p["name:en"]
    if cat and is_poi: r["c"] = f"{cat[0]}={cat[1]}"
    for k in ("addr:city","addr:district","addr:subdistrict","addr:suburb","addr:street","addr:place","addr:housenumber","addr:floor","addr:postcode","addr:full"):
        if k in p: r[k[5:]] = p[k]
    out.write(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n")
    stats[kind] = stats.get(kind, 0) + 1
    if is_poi and is_addr: stats["poi_with_addr"] = stats.get("poi_with_addr", 0) + 1
print(stats)
