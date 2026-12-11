"""Street-name -> regions index (how many counties and districts share a street name) and a POI duplicate census.

    WORK=work python3 bench/streets.py   # reads $WORK/pip/assigned.pkl, writes $WORK/bench/street-regions*.tsv"""
import pickle, collections, json, math, os, re
W = os.environ.get("WORK", "work")
os.makedirs(f"{W}/bench", exist_ok=True)
d = pickle.load(open(f"{W}/pip/assigned.pkl", "rb"))
CITY2CODE = {"臺北市":"TPE","新北市":"NWT","基隆市":"KEE","桃園市":"TAO","新竹市":"HSZ","新竹縣":"HSQ","苗栗縣":"MIA","臺中市":"TXG","彰化縣":"CHA","南投縣":"NAN","雲林縣":"YUN","嘉義市":"CYI","嘉義縣":"CYQ","臺南市":"TNN","高雄市":"KHH","屏東縣":"PIF","宜蘭縣":"ILA","花蓮縣":"HUA","臺東縣":"TTT","澎湖縣":"PEN","金門縣":"KIN","連江縣":"LIE"}
# base street name: strip lane/alley tails so 中正路514巷 counts under 中正路
base = lambda s: re.split(r"\d+巷", s)[0]
by_street = collections.defaultdict(collections.Counter); by_sd = collections.defaultdict(collections.Counter)
for k, c in zip(d["door_keys"], d["door_county"]):
    c = c or CITY2CODE[k[0]]; b = base(k[2])
    by_street[b][c] += 1; by_sd[b][(c, k[1])] += 1
# also POI addresses and POI-less streets are covered by doors already
n = len(by_street)
hist = collections.Counter(min(len(v), 6) for v in by_street.values())
print("distinct base street names", n, "| counties per name:", {("6+" if k == 6 else k): v for k, v in sorted(hist.items())})
top = sorted(by_street.items(), key=lambda kv: -len(kv[1]))[:12]
print("most widespread:", [(s, len(v), len(by_sd[s])) for s, v in top])
dist_hist = collections.Counter(min(len(v), 11) for v in by_sd.values())
print("districts per name:", {("11+" if k == 11 else k): v for k, v in sorted(dist_hist.items())})
# index file: name \t county:district_index:doors ... (district names via a table)
dists = sorted({cd for v in by_sd.values() for cd in v}); di = {x: i for i, x in enumerate(dists)}
with open(f"{W}/bench/street-regions.tsv", "w") as f:
    f.write("\n".join(f"{c}\t{dn}" for c, dn in dists) + "\n\n")
    for s in sorted(by_sd):
        f.write(s + "\t" + " ".join(f"{di[cd]}:{n}" for cd, n in by_sd[s].most_common()) + "\n")
with open(f"{W}/bench/street-regions-nocount.tsv", "w") as f:
    f.write("\n".join(f"{c}\t{dn}" for c, dn in dists) + "\n\n")
    for s in sorted(by_sd):
        f.write(s + "\t" + " ".join(str(di[cd]) for cd, _ in by_sd[s].most_common()) + "\n")
print("districts referenced", len(dists))
# POI duplicates: same normalized name, within 50 m
pois = d["pois"]
norm = lambda s: s.replace("臺", "台").replace(" ", "").lower()
cells = collections.defaultdict(list); dup = 0; dup_same_cat = 0; examples = []
for i, p in enumerate(pois):
    key = (norm(p["n"]), p["lat"] // 50, p["lon"] // 50)
    for di_ in (-1, 0, 1):
        for dj in (-1, 0, 1):
            for j in cells.get((key[0], key[1] + di_, key[2] + dj), ()):
                q = pois[j]
                if math.hypot((p["lat"] - q["lat"]) * 1.113, (p["lon"] - q["lon"]) * 1.01) <= 50:
                    dup += 1; dup_same_cat += p["c"] == q["c"]
                    if len(examples) < 8: examples.append((p["n"], p["c"], q["c"], p["id"], q["id"]))
                    break
            else: continue
            break
        else: continue
        break
    cells[key].append(i)
print("POIs", len(pois), "with a same-name POI within 50 m:", dup, f"({dup/len(pois):.1%}); same category:", dup_same_cat)
print(examples)
