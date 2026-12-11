#!/usr/bin/env bash
# Compressed sizes of the benchmark variants for all of Taiwan: concatenate the per-county files of each variant, then zstd -19
# and Brotli 11. Run after interp.py run.   WORK=work bench/sizes.sh
set -euo pipefail
W=${WORK:-work}/bench
here=$(cd "$(dirname "$0")/.." && pwd)
mkdir -p "$W/tw"
for v in lossless q5 q10 b5 b10 b25 b50; do for e in tsv bin; do
  cat $(ls "$W"/*."$v"."$e" | grep -v /tw/ | sort) > "$W/tw/TW.$v.$e"
done; done
cd "$W/tw"
ls TW.* | xargs -P 6 -I{} sh -c 'echo "{} $(stat -c %s {}) $(zstd -19 --long=27 -q -c {} | wc -c) $(node '"$here"'/scripts/brotli.js < {} | wc -c)"' | sort
