#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
rev=962fb06ef50353bf64fdfea390da231c03200bd6
mkdir -p .build
if [[ ! -d .build/modern ]]; then
  git init -q .build/modern
  git -C .build/modern fetch --depth 1 https://github.com/TaWeiTu/combinatorial-max-flow.git "$rev"
  git -C .build/modern checkout --detach FETCH_HEAD
fi
test "$(git -C .build/modern rev-parse HEAD)" = "$rev"
git -C .build/modern diff --quiet HEAD -- src
g++ -std=c++2b -O2 -DNDEBUG -include limits -I.build/modern/src bench.cc .build/modern/src/*.cc -o .build/bench
