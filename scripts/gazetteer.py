"""$WORK/admin/admin.geojsonseq (admin_level 4/7/8/9 relations) -> $WORK/admin/gazetteer.tsv and simplified county/district
polygons (admin-poly-<tolerance>m.txt). Needs shapely."""
import json, os, sys
from shapely.geometry import shape, Point
from shapely import STRtree
COUNTY_RIDS = {1293250:"TPE",1527220:"NWT",1296154:"KEE",2770986:"TAO",2849488:"HSZ",2912613:"HSQ",2915592:"MIA",2921154:"TXG",2917549:"CHA",2497975:"NAN",
    2915930:"YUN",2790418:"CYI",2908173:"CYQ",2418506:"TNN",2127079:"KHH",2775815:"PIF",2912630:"ILA",2921156:"HUA",2921155:"TTT",3339738:"PEN",3339695:"KIN",3777249:"LIE"}
W = os.environ.get("WORK", "work")
B = f"{W}/admin"
units = []
for line in open(f"{B}/admin.geojsonseq", "rb"):
    f = json.loads(line.lstrip(b"\x1e")); p = f["properties"]
    if p.get("@type") != "relation": continue
    lv = p.get("admin_level")
    if lv not in ("4", "7", "8", "9"): continue
    if lv == "4" and p["@id"] not in COUNTY_RIDS: continue
    g = shape(f["geometry"])
    if not g.is_valid: g = g.buffer(0)
    units.append({"rid": p["@id"], "lv": int(lv), "name": p.get("name", ""), "en": p.get("name:en", ""), "alt": p.get("alt_name", ""),
                  "short": p.get("short_name", ""), "g": g})
counties = [u for u in units if u["lv"] == 4]
districts = [u for u in units if u["lv"] in (7, 8)]
villages = [u for u in units if u["lv"] == 9]
print("counties", len(counties), "districts", len(districts), "villages", len(villages), "missing counties", set(COUNTY_RIDS.values()) - {COUNTY_RIDS[u["rid"]] for u in counties})
def parent_of(children, parents):
    tree = STRtree([p["g"] for p in parents]); miss = 0
    for c in children:
        pt = c["g"].representative_point()
        hits = [parents[i] for i in tree.query(pt, predicate="within")] if True else []
        hits = [parents[i] for i in tree.query(pt) if parents[i]["g"].contains(pt)]
        if hits: c["parent"] = hits[0]["rid"]
        else:
            # fall back to the parent with the largest overlap
            best = max((parents[i] for i in tree.query(c["g"])), key=lambda p: p["g"].intersection(c["g"]).area, default=None)
            ok = best is not None and best["g"].intersection(c["g"]).area > 0.5 * c["g"].area
            c["parent"] = best["rid"] if ok else None; miss += 1
    return miss
print("district parents by overlap fallback:", parent_of(districts, counties))
# Kaohsiung's county relation does not assemble from this extract: its districts are the unparented ones whose names
# appear under 高雄市 in the address data; the county polygon is their union
import pickle
from shapely.ops import unary_union
khh_names = {k[1] for k in pickle.load(open(f"{W}/pip/assigned.pkl", "rb"))["door_keys"] if k[0] == "高雄市"}
orphans = [d for d in districts if not d.get("parent")]
khh = [d for d in orphans if d["name"] in khh_names]
print("unparented districts", len(orphans), "-> KHH", len(khh), "left:", [d["name"] for d in orphans if d not in khh])
COUNTY_RIDS[2127079] = "KHH"
kc = {"rid": 2127079, "lv": 4, "name": "高雄市", "en": "Kaohsiung", "alt": "", "short": "", "g": unary_union([d["g"] for d in khh])}
counties.append(kc)
for d in khh: d["parent"] = 2127079
print("village parents by overlap fallback:", parent_of(villages, districts))
# KHH county polygon is incomplete in the extract: districts with no county parent
print("districts without county:", [d["name"] for d in districts if not d.get("parent")][:20])
rows = []
for u in counties + districts + villages:
    pt = u["g"].representative_point(); b = u["g"].bounds
    code = COUNTY_RIDS.get(u["rid"], "")
    rows.append([u["rid"], u["lv"], code, u.get("parent") or "", u["name"], u["en"], u["alt"], u["short"],
                 round(pt.y * 1e5), round(pt.x * 1e5), *(round(v * 1e5) for v in (b[1], b[0], b[3], b[2]))])
with open(f"{B}/gazetteer.tsv", "w") as f:
    for r in rows: f.write("\t".join(map(str, r)) + "\n")
with open(f"{B}/gazetteer-noVillages.tsv", "w") as f:
    for r in rows:
        if r[1] != 9: f.write("\t".join(map(str, r)) + "\n")
# simplified polygons (county + district), delta-coded ints
for tol_m in (50, 100, 250):
    tol = tol_m / 111000
    out = []
    for u in counties + districts:
        s = u["g"].simplify(tol, preserve_topology=True)
        polys = [s] if s.geom_type == "Polygon" else list(getattr(s, "geoms", []))
        out.append(f"#{u['rid']}")
        for poly in polys:
            px = py = 0; line = []
            for x, y in poly.exterior.coords:
                X, Y = round(x * 1e5), round(y * 1e5); line.append(f"{Y - py},{X - px}"); px, py = X, Y
            out.append(" ".join(line))
    open(f"{B}/admin-poly-{tol_m}m.txt", "w").write("\n".join(out) + "\n")
