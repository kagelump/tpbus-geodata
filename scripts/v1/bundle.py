"""assigned.pkl -> $WORK/dist/osm-20261114/v1/<region>/{pois.tar, full.tar, geocode.sqlite}[ .gz .zst .br .xz] + manifest.json."""
import collections, hashlib, io, json, os, pickle, sqlite3, subprocess, tarfile, time, concurrent.futures as cf
W = os.environ.get("WORK", "work")
OUT = f"{W}/dist/osm-20261114/v1"
NAMES = {"TPE": ("臺北市", "Taipei City"), "NWT": ("新北市", "New Taipei City"), "KEE": ("基隆市", "Keelung City"), "TAO": ("桃園市", "Taoyuan City"),
         "HSZ": ("新竹市", "Hsinchu City"), "HSQ": ("新竹縣", "Hsinchu County"), "MIA": ("苗栗縣", "Miaoli County"), "TXG": ("臺中市", "Taichung City"),
         "CHA": ("彰化縣", "Changhua County"), "NAN": ("南投縣", "Nantou County"), "YUN": ("雲林縣", "Yunlin County"), "CYI": ("嘉義市", "Chiayi City"),
         "CYQ": ("嘉義縣", "Chiayi County"), "TNN": ("臺南市", "Tainan City"), "KHH": ("高雄市", "Kaohsiung City"), "PIF": ("屏東縣", "Pingtung County"),
         "ILA": ("宜蘭縣", "Yilan County"), "HUA": ("花蓮縣", "Hualien County"), "TTT": ("臺東縣", "Taitung County"), "PEN": ("澎湖縣", "Penghu County"),
         "KIN": ("金門縣", "Kinmen County"), "LIE": ("連江縣", "Lienchiang County"), "TW": ("臺灣", "All of Taiwan")}
CITY2CODE = {zh: code for code, (zh, _en) in NAMES.items() if code != "TW"}

d = pickle.load(open(f"{W}/pip/assigned.pkl", "rb"))
pois, doors, door_keys = d["pois"], d["doors"], d["door_keys"]
door_county = [c or CITY2CODE.get(k[0]) for c, k in zip(d["door_county"], door_keys)]
grid = {}
for k, c in zip(door_keys, door_county):
    if c:
        la, lo = doors[k]
        grid.setdefault((la // 1000, lo // 1000), collections.Counter())[c] += 1  # 0.01 deg cells
def nearest(la, lo):
    for r in (0, 1, 2):
        cnt = collections.Counter()
        for i in range(-r, r + 1):
            for j in range(-r, r + 1):
                cnt.update(grid.get((la // 1000 + i, lo // 1000 + j), {}))
        if cnt:
            return cnt.most_common(1)[0][0]
    return None
poi_county, how = [], collections.Counter()
for p, c in zip(pois, d["poi_county"]):
    if c: how["boundary"] += 1
    elif CITY2CODE.get(p["addr"][0]): c = CITY2CODE[p["addr"][0]]; how["addr:city"] += 1
    else:
        c = nearest(p["lat"], p["lon"]); how["nearest address" if c else "none"] += 1
    poi_county.append(c)
print("poi county from", dict(how), "; doors without county", door_county.count(None), flush=True)

def build(code):
    ps = [p for p, c in zip(pois, poi_county) if code == "TW" or c == code]
    ks = [k for k, c in zip(door_keys, door_county) if code == "TW" or c == code]
    streets = sorted({k[:3] for k in ks} | {p["addr"] for p in ps if p["addr"][2]})
    sid = {s: i for i, s in enumerate(streets)}
    cats = sorted({p["c"] for p in ps}); cid = {c: i for i, c in enumerate(cats)}
    base = f"{OUT}/{code}"; os.makedirs(base, exist_ok=True)
    def tsv(rows): return "".join("\t".join(map(str, r)) + "\n" for r in rows).encode()
    streets_t = tsv(streets); cats_t = tsv([(c,) for c in cats])
    dl, prev = [], (None, 0, 0)
    for k in sorted(ks, key=lambda k: (sid[k[:3]], k[3])):
        s, (la, lo) = sid[k[:3]], doors[k]
        if s != prev[0]: dl.append((f"#{s}", la, lo)); dl.append((k[3],)); prev = (s, la, lo); continue
        dl.append((k[3], la - prev[1], lo - prev[2])); prev = (s, la, lo)
    ps_sorted = sorted(ps, key=lambda p: (p["lat"], p["lon"]))
    pois_full = tsv((p["n"], p["en"], cid[p["c"]], p["lat"], p["lon"], sid.get(p["addr"], "") if p["addr"][2] else "", p["num"], p["id"]) for p in ps_sorted)
    pois_self = tsv((p["n"], p["en"], cid[p["c"]], p["lat"], p["lon"], "".join(p["addr"]) + (p["num"] + "號" if p["num"] else ""), p["id"]) for p in ps_sorted)
    def tar(path, members):
        with tarfile.open(path, "w", format=tarfile.PAX_FORMAT) as t:
            for name, data in members:
                ti = tarfile.TarInfo(name); ti.size = len(data); ti.mtime = 0; ti.mode = 0o644
                t.addfile(ti, io.BytesIO(data))
    tar(f"{base}/pois.tar", [("cats.tsv", cats_t), ("pois.tsv", pois_self)])
    tar(f"{base}/full.tar", [("streets.tsv", streets_t), ("cats.tsv", cats_t), ("doors.tsv", tsv(dl)), ("pois.tsv", pois_full)])
    db = f"{base}/geocode.sqlite"
    if os.path.exists(db): os.remove(db)
    con = sqlite3.connect(db)
    con.executescript("""
      PRAGMA page_size=4096;
      CREATE TABLE meta(k TEXT PRIMARY KEY, v TEXT);
      CREATE TABLE street(id INTEGER PRIMARY KEY, city TEXT, district TEXT, name TEXT);
      CREATE TABLE door(street INTEGER, num TEXT, lat INTEGER, lon INTEGER, PRIMARY KEY(street, num)) WITHOUT ROWID;
      CREATE TABLE cat(id INTEGER PRIMARY KEY, tag TEXT);
      CREATE TABLE poi(id INTEGER PRIMARY KEY, name TEXT, en TEXT, cat INTEGER, lat INTEGER, lon INTEGER, street INTEGER, num TEXT, osm TEXT);
      CREATE VIRTUAL TABLE poi_fts USING fts5(name, en, content='poi', content_rowid='id', tokenize='trigram', detail='none');
      CREATE VIRTUAL TABLE street_fts USING fts5(city, district, name, content='street', content_rowid='id', tokenize='trigram', detail='none');
    """)
    con.executemany("INSERT INTO meta VALUES (?,?)", [("source", "OpenStreetMap, Geofabrik taiwan-261114.osm.pbf (2026-11-14T21:20:41Z)"),
        ("license", "ODbL 1.0, © OpenStreetMap contributors"), ("region", code), ("coords", "lat/lon integers, degrees x 1e5"), ("format", "v1")])
    con.executemany("INSERT INTO street VALUES (?,?,?,?)", ((i, *s) for i, s in enumerate(streets)))
    con.executemany("INSERT INTO cat VALUES (?,?)", ((i, c) for i, c in enumerate(cats)))
    con.executemany("INSERT INTO door VALUES (?,?,?,?)", ((sid[k[:3]], k[3], *doors[k]) for k in ks))
    con.executemany("INSERT INTO poi VALUES (?,?,?,?,?,?,?,?,?)", ((i, p["n"], p["en"] or None, cid[p["c"]], p["lat"], p["lon"],
                    sid.get(p["addr"]) if p["addr"][2] else None, p["num"] or None, p["id"]) for i, p in enumerate(ps_sorted)))
    con.execute("INSERT INTO poi_fts(poi_fts) VALUES('rebuild')"); con.execute("INSERT INTO street_fts(street_fts) VALUES('rebuild')")
    con.execute("CREATE INDEX poi_geo ON poi(lat, lon)")
    con.commit(); con.execute("VACUUM"); con.close()
    return code, {"pois": len(ps), "addresses": len(ks), "streets": len(streets)}

ENC = {".gz": ["gzip", "-9", "-n", "-c"], ".zst": ["zstd", "-19", "--long=27", "-q", "-c"], ".xz": ["xz", "-9", "-T1", "-c"],
       ".br": ["node", "-e", "const z=require('zlib'),f=require('fs');const b=f.readFileSync(0);process.stdout.write(z.brotliCompressSync(b,{params:{[z.constants.BROTLI_PARAM_QUALITY]:11,[z.constants.BROTLI_PARAM_LGWIN]:24,[z.constants.BROTLI_PARAM_SIZE_HINT]:b.length}}))"]}
def encode(path, ext):
    with open(path, "rb") as src, open(path + ext + ".tmp", "wb") as dst:
        subprocess.run(ENC[ext], stdin=src, stdout=dst, check=True)
    os.replace(path + ext + ".tmp", path + ext)

def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

t0 = time.time()
counts = dict(build(c) for c in NAMES)
print("built", round(time.time() - t0), "s", flush=True)
jobs = [(f"{OUT}/{c}/{f}", e) for c in NAMES for f in ("pois.tar", "full.tar", "geocode.sqlite") for e in ENC]
jobs.sort(key=lambda j: -os.path.getsize(j[0]))  # biggest first
with cf.ThreadPoolExecutor(7) as ex:
    list(ex.map(lambda j: encode(*j), jobs))
print("encoded", round(time.time() - t0), "s", flush=True)
manifest = {"name": "tpbus geodata: POIs and addresses", "version": "osm-20261114/v1",
            "source": {"file": "taiwan-261114.osm.pbf", "provider": "Geofabrik", "osmTimestamp": "2026-11-14T21:20:41Z"},
            "license": "ODbL 1.0. Attribution: © OpenStreetMap contributors. Derivative database: offer under ODbL.",
            "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "regions": {}}
for c, (zh, en) in NAMES.items():
    files = {}
    for f in sorted(os.listdir(f"{OUT}/{c}")):
        p = f"{OUT}/{c}/{f}"
        files[f] = {"bytes": os.path.getsize(p), "sha256": sha(p)}
    manifest["regions"][c] = {"name": zh, "nameEn": en, **counts[c], "files": files}
json.dump(manifest, open(f"{OUT}/manifest.json", "w"), ensure_ascii=False, indent=1)
print("done", round(time.time() - t0), "s")
