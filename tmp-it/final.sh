#!/bin/bash
# Final numbers for the Italian pack, on a runner. Runs the test split ONCE.
set -euxo pipefail
O=/tmp/out/final; mkdir -p $O; date -u > $O/date.txt
git worktree add /tmp/main origin/main; (cd /tmp/main && cargo build --locked --release -p gib-bench); M=/tmp/main/target/release/gib-bench
# Two builds from the sources, other hash seeds
mkdir -p /tmp/b1 /tmp/b2
PYTHONHASHSEED=1 python3 languages/it/build.py --cache /tmp/data --out /tmp/b1/model.bin > $O/build1.txt & P=$!

PYTHONHASHSEED=77 python3 languages/it/build.py --cache /tmp/data --out /tmp/b2/model.bin > $O/build2.txt; wait $P
cmp /tmp/b1/model.bin /tmp/b2/model.bin; cmp /tmp/b1/build.json /tmp/b2/build.json
cp /tmp/b1/model.bin /tmp/b1/build.json languages/it/; sha256sum languages/it/model.bin | tee $O/sha.txt
grep -q 20ce04b5c240edbf9718e4b6726fa291958d010e30278ebbbdd1b52c14ec8252 $O/sha.txt
mkdir -p /tmp/main/languages/it; cp languages/it/model.bin /tmp/main/languages/it/; $M fit --lang it > $O/fit.txt; cp /tmp/main/languages/it/calibration.txt languages/it/; cp languages/it/calibration.txt /tmp/cal1
cargo build --locked --release -p gib-bench; B=target/release/gib-bench
$B fit --lang it > $O/refit.txt; cmp languages/it/calibration.txt /tmp/cal1
cp languages/it/{model.bin,build.json,calibration.txt} $O/; sha256sum $O/calibration.txt >> $O/sha.txt
$B gate --write --lang it; cp bench/expected/v1/it.tsv $O/
$B gate | tee $O/gate.txt
$M --corpus v1 --split dev --no-latency --tsv $O/dev_main.tsv > $O/dev_main.txt
$B --corpus v1 --split dev --no-latency --tsv $O/dev_it.tsv > $O/dev_it.txt
for i in 1 2 3 4; do for b in $M $B; do echo "$b"; $b latency --check 2>&1 | grep packs: ; done; done > $O/lat.txt
for i in 1 2; do for b in $M $B; do echo "$b"; $b latency --synthetic 12 --check 2>&1 | grep packs: ; done; done > $O/lat_syn.txt || true
python3 languages/it/build.py audit --cache /tmp/data > $O/audit.txt
$M --corpus v1 --split test --no-latency --tsv $O/test_main.tsv > $O/test_main.txt
$B --corpus v1 --split test --no-latency --tsv $O/test_it.tsv > $O/test_it.txt
