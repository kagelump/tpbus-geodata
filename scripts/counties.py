"""records.jsonl -> county of every POI and address ($WORK/pip/assigned.pkl) (point-in-polygon via osmium extract)."""
import json, os, subprocess, sys, collections
W = os.environ.get("WORK", "work")
COUNTIES = {"TPE": 1293250, "NWT": 1527220, "KEE": 1296154, "TAO": 2770986, "HSZ": 2849488, "HSQ": 2912613, "MIA": 2915592,
            "TXG": 2921154, "CHA": 2917549, "NAN": 2497975, "YUN": 2915930, "CYI": 2790418, "CYQ": 2908173, "TNN": 2418506,
            "KHH": 2127079, "PIF": 2775815, "ILA": 2912630, "HUA": 2921156, "TTT": 2921155, "PEN": 3339738, "KIN": 3339695, "LIE": 3777249}

def norm_num(s):
    s = s.strip()
    return s[:-1] if s.endswith("號") else s

def norm_city(s):
    return s.replace("台", "臺").replace("巿", "市").lstrip("=")

doors, pois = {}, []
for line in open(f"{W}/records.jsonl"):
    r = json.loads(line)
    lat5, lon5 = round(r["lat"] * 1e5), round(r["lon"] * 1e5)
    city = norm_city(r.get("city", ""))
    street = r.get("street") or r.get("place", "")
    if r["k"] in ("poi", "place") or r.get("n"):
        pois.append({"n": r.get("n", ""), "en": r.get("en", ""), "c": r.get("c", "place=" if r["k"] == "place" else "named="),
                     "lat": lat5, "lon": lon5, "addr": (city, r.get("district", ""), street), "num": norm_num(r.get("housenumber", "")), "id": r["id"]})
    if "housenumber" in r and city:
        key = (city, r.get("district", ""), street, norm_num(r["housenumber"]))
        doors.setdefault(key, (lat5, lon5))
door_keys = list(doors)
print(f"pois {len(pois)} doors {len(door_keys)}", flush=True)

# point-in-polygon: every POI and door as a bare node, clipped by the 22 county boundaries in one osmium pass
os.makedirs(f"{W}/pip", exist_ok=True)
with open(f"{W}/pip/points.opl", "w") as f:
    for i, p in enumerate(pois):
        f.write(f"n{i + 1} v1 x{p['lon'] / 1e5:.5f} y{p['lat'] / 1e5:.5f}\n")
    base = len(pois)
    for j, k in enumerate(door_keys):
        la, lo = doors[k]
        f.write(f"n{base + j + 1} v1 x{lo / 1e5:.5f} y{la / 1e5:.5f}\n")
cfg = {"extracts": []}
for code, rid in COUNTIES.items():
    poly = f"{W}/pip/{code}.osm.pbf"
    if not os.path.exists(poly):
        r = subprocess.run(["osmium", "getid", "-v", "-r", "-O", "-o", poly, os.environ["PBF"], f"r{rid}"], capture_output=True, text=True)
        if not os.path.exists(poly):
            raise SystemExit(r.stderr[-500:])
        if r.returncode:  # members outside the Geofabrik extract (e.g. far islands): the polygon is built from what is there
            print(code, "boundary incomplete:", [l for l in r.stderr.splitlines() if "Did not find" in l], flush=True)
    cfg["extracts"].append({"output": f"{code}.opl", "output_format": "opl", "polygon": {"file_name": poly, "file_type": "osm"}})
json.dump(cfg, open(f"{W}/pip/config.json", "w"))
subprocess.run(["osmium", "extract", "-O", "-s", "simple", "-c", f"{W}/pip/config.json", "-d", f"{W}/pip", f"{W}/pip/points.opl"], check=True)
county = {}
for code in COUNTIES:
    for line in open(f"{W}/pip/{code}.opl"):
        nid = int(line.split(" ", 1)[0][1:])
        county.setdefault(nid, code)  # first wins on a shared border point
poi_county = [county.get(i + 1) for i in range(len(pois))]
door_county = [county.get(len(pois) + j + 1) for j in range(len(door_keys))]
print("unassigned pois", poi_county.count(None), "doors", door_county.count(None), flush=True)
json.dump({"poi": collections.Counter(c or "-" for c in poi_county), "door": collections.Counter(c or "-" for c in door_county)},
          open(f"{W}/pip/counts.json", "w"), indent=1)
# hand the assignment to the builder
import pickle
pickle.dump({"pois": pois, "doors": doors, "door_keys": door_keys, "poi_county": poi_county, "door_county": door_county},
            open(f"{W}/pip/assigned.pkl", "wb"))
