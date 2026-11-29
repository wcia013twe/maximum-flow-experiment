# Maximum flow experiment

Use the 30 saved DIMACS files in [graphs](graphs/) as identical inputs to Ford–Fulkerson (DFS), Edmonds–Karp, Goldberg–Tarjan, and the FOCS 2025 solver. No generators or dependencies are needed to distribute the inputs. [manifest.csv](manifest.csv) lists each file’s vertex and arc counts, seed, reference maximum-flow value, and SHA-256 digest.

| Vertices | Washington RLG rows × columns | RMF frame side × side × frames | Seeds per family |
|---:|---|---|---|
| 12 | 5 × 2 | 2 × 2 × 3 | 1–5 |
| 20 | 3 × 6 | 2 × 2 × 5 | 1–5 |
| 32 | 5 × 6 | 2 × 2 × 8 | 1–5 |

These are small instances generated from the [DIMACS challenge families](https://coral.ise.lehigh.edu/flow-challenge-2-0/max-flow-instances-and-generators/). The Washington capacity parameter is 100. RMF uses c1=1 and c2=100. The [file specification](https://coral.ise.lehigh.edu/flow-challenge-2-0/mf-definition-and-format/) defines the source, sink, and directed capacitated arcs.

## Verify or regenerate

From the repository root on Linux or WSL, check the files and reference values with Python 3.8 or newer:

```bash
python3 manifest.py | diff - manifest.csv
```

To regenerate the files, run `bash generate.sh`. It downloads and checksum-verifies the official sources on the first run, then uses GCC, make, unzip, curl, sha256sum and Python 3. The source cache lives in `.build/`. If your network blocks curl, download the [Washington source](https://coral.ise.lehigh.edu/wp-content/uploads/washington.c) and [RMF archive](https://coral.ise.lehigh.edu/flow-challenge-2-0/files/2026/09/genrmfDimacs.zip) into that directory as `washington.c` and `genrmf.zip`, then rerun. The build adds an explicit success return to the legacy Washington main function. Compare regenerated files against the committed version with `git diff --exit-code -- graphs manifest.csv`.

## Collect runtime measurements

Run each solver on every saved file on the same machine. Preserve arc order, start each repetition with fresh state, exclude file parsing, and include solver-specific preprocessing. Check every flow value against the manifest. Record file, solver, repetition, elapsed time, and flow value. For each family and size, report the median of the five per-file median times, plus the number of timeouts. The manifest values were computed with a reference BFS augmenting-path solver and checked against the resulting cut capacity.
