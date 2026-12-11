"""House-number interpolation benchmark. Per county: group doors by street (lanes/alleys are part of the street name
in this data) and parity, order by number, then for each error budget keep the fewest anchors such that every door
reconstructs (linear interpolation by number between anchors) within the budget. Also leave-one-out error: predict each door
from its parity neighbours alone. Writes $WORK/bench/<code>.json and $WORK/bench/<code>.<variant>.{tsv,bin}.

    WORK=work python3 bench/interp.py split   # $WORK/pip/assigned.pkl -> one input per county
    WORK=work python3 bench/interp.py run     # 6 processes, a few minutes

The binary here is the benchmark encoding, not the release format (scripts/addrpack.py)."""
import json, math, os, pickle, re, sys, collections
W = os.environ.get("WORK", "work")
BUDGETS = [5, 10, 25, 50]
NUM = re.compile(r"(臨|建)?(\d+)號?(?:(?:之|-|附)(\d+))?號?")
M_LAT = 1.1132   # metres per 1e-5 deg latitude
def m_lon(lat5): return 1.1132 * math.cos(math.radians(lat5 / 1e5))

def dist(a, b):
    return math.hypot((a[0] - b[0]) * M_LAT, (a[1] - b[1]) * m_lon(a[0]))

def kind(street, sub):
    k = "alley" if "弄" in street else "lane" if "巷" in street else "street"
    return k + ("+之" if sub else "")

def interp(pa, pb, x):
    (xa, la, oa), (xb, lb, ob) = pa, pb
    if xb == xa: return (la, oa)
    t = (x - xa) / (xb - xa)
    return (la + t * (lb - la), oa + t * (ob - oa))

def greedy(pts, budget):
    """pts: list of (x, lat, lon) sorted by x. Returns anchor indices (always first and last) and per-point errors."""
    n = len(pts); anchors = [0]; i = 0
    while i < n - 1:
        j = i + 1
        best = j
        while j < n:
            ok = True
            for k in range(i + 1, j):
                if dist(interp(pts[i], pts[j], pts[k][0]), pts[k][1:]) > budget: ok = False; break
            if not ok: break
            best = j; j += 1
            if j - i > 400: break  # cap the window; long streets get an anchor at least every 400 doors
        anchors.append(best); i = best
    a = anchors
    errs = [0.0] * len(a)  # anchors are stored exactly
    for s in range(len(a) - 1):
        for k in range(a[s] + 1, a[s + 1]):
            errs.append(dist(interp(pts[a[s]], pts[a[s + 1]], pts[k][0]), pts[k][1:]))
    return anchors, errs

def pct(v, q):
    if not v: return None
    v = sorted(v); return round(v[min(len(v) - 1, int(q * len(v)))], 1)

def varint(n, out):
    while True:
        b = n & 0x7F; n >>= 7
        if n: out.append(b | 0x80)
        else: out.append(b); return
def zz(n): return (n << 1) ^ (n >> 63)

def run(code):
    doors = pickle.load(open(f"{W}/bench/{code}.in.pkl", "rb"))   # list of ((city, district, street, num), (lat5, lon5))
    groups = collections.defaultdict(list); odd = []
    for (city, dist_, street, num), (lat, lon) in doors:
        m = NUM.fullmatch(num)
        if not m: odd.append(num); continue
        pre, base, sub = m.group(1) or "", int(m.group(2)), int(m.group(3) or 0)
        groups[(city, dist_, pre + street, base % 2)].append((base + sub / 1000, lat, lon, num, sub))
    res = {"doors": len(doors), "irregular": len(odd), "groups": len(groups), "loo": {}, "budgets": {}}
    loo = collections.defaultdict(list); single = 0
    for (c, d, street, par), g in groups.items():
        g.sort()
        if len(g) < 3: single += len(g); continue
        for k in range(1, len(g) - 1):
            e = dist(interp(g[k - 1][:3], g[k + 1][:3], g[k][0]), g[k][1:3])
            loo[kind(street, g[k][4])].append(e); loo["all"].append(e)
    res["inGroupsUnder3"] = single
    res["loo"] = {k: {"n": len(v), "median": pct(v, .5), "p90": pct(v, .9), "p95": pct(v, .95), "p99": pct(v, .99), "max": pct(v, 1)} for k, v in loo.items()}
    # encodings: lossless (every door an anchor) and per budget; text and varint binary
    order = sorted(groups)
    sid = {}
    for (c, d, s, par) in order: sid.setdefault((c, d, s), len(sid))
    variants = {"lossless": None, "q5": 5, "q10": 10, **{f"b{b}": b for b in BUDGETS}}
    for name, param in variants.items():
        txt, binb, kept, errs = [], bytearray(), 0, []
        for key in order:
            g = groups[key]
            pts = [(x, la, lo) for x, la, lo, _n, _s in g]
            if name.startswith("b") and len(g) >= 2:
                anchors, e = greedy(pts, param); errs += e; aset = set(anchors)
            else:
                aset = set(range(len(g)))
            txt.append(f"#{sid[key[:3]]}")
            varint(sid[key[:3]] * 2 + key[3], binb); varint(len(g), binb)
            prev = None; pn = 0
            for i, (x, la, lo, num, sub) in enumerate(g):
                if name in ("q5", "q10"):
                    q = param * 0.9  # 1e-5 deg ~ 1.1 m lat
                    la2, lo2 = int(round(la / q) * q), int(round(lo / q) * q)
                    errs.append(dist((la2, lo2), (la, lo))); la, lo = la2, lo2
                base = int(x); flag = i in aset
                varint(zz(base - pn) * 2 + flag, binb); varint(sub, binb); pn = base
                if flag:
                    kept += 1
                    if prev is None: txt.append(f"{num}\t{la}\t{lo}"); varint(la, binb); varint(lo, binb)
                    else:
                        txt.append(f"{num}\t{la - prev[0]}\t{lo - prev[1]}"); varint(zz(la - prev[0]), binb); varint(zz(lo - prev[1]), binb)
                    prev = (la, lo)
                else:
                    txt.append(num)
        txt.append("!" + "\t".join(odd))
        open(f"{W}/bench/{code}.{name}.tsv", "w").write("\n".join(txt) + "\n")
        open(f"{W}/bench/{code}.{name}.bin", "wb").write(bytes(binb))
        res["budgets"][name] = {"anchors": kept, "anchorShare": round(kept / max(1, len(doors)), 4),
                                "errMedian": pct(errs, .5), "errP95": pct(errs, .95), "errMax": pct(errs, 1)}
    json.dump(res, open(f"{W}/bench/{code}.json", "w"), ensure_ascii=False, indent=1)
    print(code, res["doors"], {k: v["anchorShare"] for k, v in res["budgets"].items()}, flush=True)

if __name__ == "__main__":
    if sys.argv[1] == "split":
        os.makedirs(f"{W}/bench", exist_ok=True)
        d = pickle.load(open(f"{W}/pip/assigned.pkl", "rb"))
        CITY2CODE = {"臺北市":"TPE","新北市":"NWT","基隆市":"KEE","桃園市":"TAO","新竹市":"HSZ","新竹縣":"HSQ","苗栗縣":"MIA","臺中市":"TXG","彰化縣":"CHA","南投縣":"NAN","雲林縣":"YUN","嘉義市":"CYI","嘉義縣":"CYQ","臺南市":"TNN","高雄市":"KHH","屏東縣":"PIF","宜蘭縣":"ILA","花蓮縣":"HUA","臺東縣":"TTT","澎湖縣":"PEN","金門縣":"KIN","連江縣":"LIE"}
        by = collections.defaultdict(list)
        for k, c in zip(d["door_keys"], d["door_county"]):
            by[c or CITY2CODE[k[0]]].append((k, d["doors"][k]))
        for c, v in by.items(): pickle.dump(v, open(f"{W}/bench/{c}.in.pkl", "wb"))
        print({c: len(v) for c, v in by.items()})
    else:
        from multiprocessing import Pool
        codes = sorted((f[:-7] for f in os.listdir(f"{W}/bench") if f.endswith(".in.pkl")), key=lambda c: -os.path.getsize(f"{W}/bench/{c}.in.pkl"))
        with Pool(6) as p: p.map(run, codes)
