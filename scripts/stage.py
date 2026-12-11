"""$WORK/dist/osm-20261114/v1 -> $WORK/release/<tag>: release assets with flat names (<REGION>.<file>, hard links) and a
manifest.json that names each file's asset and the release's download URL.
    python3 scripts/stage.py osm-20261114-v1
    gh release create osm-20261114-v1 work/release/osm-20261114-v1/* --repo kagelump/tpbus-geodata ..."""
import json, os, shutil, sys

REPO = "kagelump/tpbus-geodata"
tag = sys.argv[1]
W = os.environ.get("WORK", "work")
src = f"{W}/dist/osm-20261114/v1"
out = f"{W}/release/{tag}"
shutil.rmtree(out, ignore_errors=True)
os.makedirs(out)
m = json.load(open(f"{src}/manifest.json"))
m["release"] = {"repo": REPO, "tag": tag, "baseUrl": f"https://github.com/{REPO}/releases/download/{tag}/"}
for code, r in m["regions"].items():
    for name, f in r["files"].items():
        f["asset"] = f"{code}.{name}"
        os.link(f"{src}/{code}/{name}", f"{out}/{f['asset']}")
json.dump(m, open(f"{out}/manifest.json", "w"), ensure_ascii=False, indent=1)
print(len(os.listdir(out)), "assets in", out)
