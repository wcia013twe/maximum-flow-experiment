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

## Run the comparison

From the repository root on Linux or WSL with Git, Python 3.8+, and a C++23-capable GNU compiler:

```bash
bash build-bench.sh
python3 benchmark.py
```

The driver implements DFS Ford–Fulkerson, BFS Edmonds–Karp, and FIFO Goldberg–Tarjan push–relabel with a current-arc cursor. The first two use the same residual graph and augmentation routine. FIFO uses the same residual graph without gap or global relabel heuristics. The fourth column links directly to the [authors’ C++ implementation](https://github.com/TaWeiTu/combinatorial-max-flow/tree/962fb06ef50353bf64fdfea390da231c03200bd6) and calls its public `MaximumFlow` entry point. The authors describe this release as an earlier version with tuned parameters. The build uses GCC with `-O2 -DNDEBUG` throughout.

The runner verifies input hashes, pins itself and child processes to one logical CPU, and shuffles the order of the 600 timing batches with seed 42. Each batch starts a fresh process. The C++ steady clock measures wall time from construction of solver state through return of the max-flow value, including preprocessing and cleanup. Parsing, process startup and verification are outside the timer. Each classical measurement averages 1,000 complete solves on fresh state over the same parsed input. Each FOCS 2025 measurement times one solve. This amortizes timer overhead for microsecond solves and gives the classical batches repeated exposure to the same input. Every solve is checked against the manifest. A flow mismatch or a 60-second batch timeout stops the run.

## Reading summary.csv

[Runtime summary by graph size](results/summary.csv) has one row per graph family and vertex count. `family` identifies Washington RLG (`rlg`) or RMF (`rmf`). `vertices` and `arcs` count nodes and directed edges in each graph. `graphs` counts the five distinct seeded inputs in that row.

Each solver column reports time per solve. Ford–Fulkerson DFS, Edmonds–Karp BFS, and Goldberg–Tarjan FIFO use microseconds (µs). FOCS 2025 uses milliseconds (ms). Multiply its value by 1,000 to compare all four in microseconds. A smaller time in the same unit means a faster solve.

For each solver, the runner takes the median of five measurements on each graph, then the median of those five graph medians. The [raw measurements](results/samples.csv) record every solver in microseconds per solve under `us_per_solve`. See the [machine and compiler](results/environment.txt) for the measurement environment.

## Explore the timings in Jupyter

Open [the interactive runtime comparison](runtime-comparison.ipynb) in JupyterLab. From the repository root, run:

```bash
python3 -m venv .build/notebook-env
source .build/notebook-env/bin/activate
python -m pip install jupyterlab ipywidgets 'plotly>=6,<7' anywidget
jupyter lab runtime-comparison.ipynb
```

Choose **Run → Run All Cells**, then use **Statistic** to select the mean, median, or sample standard deviation across five graph medians per row. The chart shows Washington RLG and RMF side by side on a shared logarithmic runtime axis in microseconds. Hover over a point for its value or click a solver in the legend to hide or show it in both panels. The statistic selector updates both panels and the table. In the table, **Summary units** matches the CSV headers. **All in µs** puts the solvers on one scale. The notebook reads the committed samples directly. GitHub shows a static preview.

## FOCS 2022 prototype feasibility check

The notebook includes a separate check of a third-party partial implementation of Chen et al. We ran the upstream solver on each saved graph once with a 60-second limit, using Python 3.12.16 and NumPy 2.1.3. The [per-file results](results/chen-prototype.csv) record a runtime only when the returned flow passed the optimum, capacity, and conservation checks. Timing includes the prototype’s binary search and excludes imports, parsing, and validation.

To reproduce on Linux, use a Python 3.12 environment with NumPy 2.1.3 and run from the repository root:

```bash
git clone https://github.com/adbo-ITU/maximum-flow-and-minimum-cost-flow-in-almost-linear-time.git .build/chen2022
git -C .build/chen2022 checkout --detach 2b136aaa86ece3f5b8ca05964948f25f6027bb03
python check_chen_prototype.py
```
