#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p .build graphs
(
  cd .build
  base=https://coral.ise.lehigh.edu
  if [[ ! -f washington.c ]]; then
    curl -fLsS "$base/wp-content/uploads/washington.c" -o washington.c.tmp
    mv washington.c.tmp washington.c
  fi
  if [[ ! -f genrmf.zip ]]; then
    curl -fLsS "$base/flow-challenge-2-0/files/2026/09/genrmfDimacs.zip" -o genrmf.zip.tmp
    mv genrmf.zip.tmp genrmf.zip
  fi
  sha256sum --check <<'HASHES'
d4fb1bf1d0f3f15892752cb369801c69412185cada4dae13fe444e24afb1c7cb  washington.c
b554ddbd7186b0f2fa83f16699d9cabac387256088dee58fa8a08f03fe2e3e2d  genrmf.zip
HASHES
  # Upstream's K&R main falls through after writing a valid graph.
  sed '/^  GraphOutput(G, f, s, t);/a\  return 0;' washington.c > washington-build.c
  gcc -std=gnu89 -O2 washington-build.c -lm -o washington
  unzip -oq genrmf.zip
  make -C genrmfDimacs
)
while read -r n rows cols frames; do
  for seed in 1 2 3 4 5; do
    .build/washington 2 "$rows" "$cols" 100 "$seed" > "graphs/rlg_n${n}_s${seed}.max"
    .build/genrmfDimacs/genrmf.exe -a 2 -b "$frames" -c1 1 -c2 100 -seed "$seed" \
      -out "graphs/rmf_n${n}_s${seed}.max"
  done
done <<'SIZES'
12 5 2 3
20 3 6 5
32 5 6 8
SIZES
python3 manifest.py > .build/manifest.csv
mv .build/manifest.csv manifest.csv
