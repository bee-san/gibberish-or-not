#!/bin/bash
# run.sh NAME "OFFSETS" [--set k=v ...]: build one model, fit and measure it at each rank offset
set -euo pipefail
N=$1; OFFS=$2; shift 2
B=target/release/gib-bench; mkdir -p out
LANGS=$(cat tmp/shipped)
if [ ! -s languages/pt/model.bin ]; then
  python3 languages/pt/build.py build --cache data --counts counts/counts.json --set rank_offset=1.5 "$@" > "out/$N.build.txt"
  cp languages/pt/build.json "out/$N.build.json"
fi
cp languages/pt/model.bin model0.bin
grep -m1 '^features' languages/es/calibration.txt > f.txt
sed -i 's|    // --- pt ---|    // --- pt ---\n    #[cfg(feature = "pt")]\n    builtin!(v, "pt");|' src/registry.rs
for off in $OFFS; do
  M=$N-$off
  python3 tmp/reoffset.py model0.bin languages/pt/model.bin "$off"
  { echo 'gon-calibration 1'; echo 'lang pt'; cat f.txt
    echo "bucket 1 inf $(awk '{for(i=2;i<=NF;i++) printf "0 "}' f.txt)| -1 0 1 2 3"; } > languages/pt/calibration.txt
  touch src/registry.rs; cargo build --locked --release -q -p gib-bench
  $B fit --lang pt > "out/$M.fit.txt"
  touch src/registry.rs; cargo build --locked --release -q -p gib-bench
  [ -s out/without.tsv ] || $B dump --langs "$LANGS" > out/without.tsv
  $B dump > "out/$M.tsv"
  python3 tmp/accentless.py | $B check > "out/$M.acc.txt"
  python3 tmp/summary.py "$M $*" out/without.tsv "out/$M.tsv" "out/$M.acc.txt" 2 > "out/$M.txt"
  $B gate > "out/$M.gate.txt" 2>&1 || true
  echo "RESULT $(head -1 "out/$M.txt")  GATE $(grep -c REGR "out/$M.gate.txt") $(grep -c '^FPR' "out/$M.gate.txt")"
  mkdir -p "out/$M"; cp languages/pt/{model.bin,calibration.txt} "out/$M/"
  if [ -n "${TESTS:-}" ]; then
    cp tmp/lang_pt.rs tests/; cargo test --locked --workspace --no-fail-fast 2>&1 | grep -E 'panicked|scored|left:|right:|^test result: F' | tee "out/$M.tests.txt" | head -20 || true
  fi
done
