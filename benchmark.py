"""Run the pinned benchmark from the repository root, sequentially on one CPU."""
import csv
import hashlib
import os
import platform
import random
import statistics
import subprocess
from pathlib import Path

# Summary label and number of microseconds per displayed unit.
solvers = {
    "DFS": ("Ford–Fulkerson DFS (µs)", 1),
    "BFS": ("Edmonds–Karp BFS (µs)", 1),
    "FIFO": ("Goldberg–Tarjan FIFO (µs)", 1),
    "FOCS25": ("FOCS 2025 (ms)", 1000),
}
cpu = min(os.sched_getaffinity(0))
os.sched_setaffinity(0, {cpu})
with open("manifest.csv") as source:
    graphs = list(csv.DictReader(source))
for graph in graphs:
    path = Path(graph["file"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != graph["sha256"]:
        raise ValueError(f"graph hash mismatch: {path}")

jobs = [(graph, solver, rep) for graph in graphs for solver in solvers for rep in range(1, 6)]
random.Random(42).shuffle(jobs)
out = Path("results")
out.mkdir(exist_ok=True)
samples = {}
with (out / "samples.tmp").open("w", newline="") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(["file", "solver", "repetition", "batch", "us_per_solve", "flow"])
    for graph, solver, rep in jobs:
        batch = 1 if solver == "FOCS25" else 1000
        cmd = [".build/bench", graph["file"], solver, str(batch), graph["max_flow"]]
        timing, flow = subprocess.check_output(cmd, text=True, timeout=60).split()
        writer.writerow([graph["file"], solver, rep, batch, timing, flow])
        samples.setdefault((graph["file"], solver), []).append(float(timing))
(out / "samples.tmp").replace(out / "samples.csv")

with (out / "summary.csv").open("w", newline="", encoding="utf-8") as f:
    writer = csv.writer(f, lineterminator="\n")
    writer.writerow(["family", "vertices", "arcs", "graphs", *[label for label, _ in solvers.values()]])
    for family, n in sorted({(g["family"], int(g["vertices"])) for g in graphs}):
        group = [g for g in graphs if g["family"] == family and int(g["vertices"]) == n]
        times = [statistics.median(statistics.median(samples[g["file"], s]) for g in group)
                 / divisor for s, (_, divisor) in solvers.items()]
        writer.writerow([family, n, group[0]["arcs"], len(group), *[f"{x:.4f}" for x in times]])
model = next(line.split(":", 1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.startswith("model name"))
compiler = subprocess.check_output(["g++", "--version"], text=True).splitlines()[0]
(out / "environment.txt").write_text(f"{model}\n{platform.platform()}\n{compiler}\nLogical CPU {cpu}\n")
