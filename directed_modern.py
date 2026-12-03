"""Run the two modern research implementations on the original directed files (Linux)."""
import argparse
import csv
import hashlib
import importlib
import itertools
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile
from time import perf_counter_ns

from directed_checks import check_manifest, read, verify


def worker(method, path, workers, seed, expected):
    random.seed(seed)
    solve = importlib.import_module(method).solve
    instance = read(path)
    start = perf_counter_ns()
    if method == "chen2022":
        value, flow = solve(*instance, workers=workers)
    else:
        value, flow = solve(*instance, workers=workers, seed=seed)
    elapsed = (perf_counter_ns() - start) / 1e6
    feasible = verify(*instance, flow, value)
    status = "verified" if feasible and value == expected else "incorrect"
    print(json.dumps({"status": status, "flow": float(value), "ms": elapsed,
                      "detail": "" if feasible else "edge-flow check failed"}))


def run_process(command, timeout):
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          start_new_session=True, text=True) as process:
        try:
            out, err = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            return {"status": "timeout", "detail": f"{timeout:g}s process limit"}
        if process.returncode:
            return {"status": "error", "detail": (err or out).strip()[-500:]}
        return json.loads(out.strip().splitlines()[-1])


def run(args):
    if args.manifest is None:
        graphs = check_manifest()
    else:
        with args.manifest.open() as stream:
            graphs = list(csv.DictReader(stream))
        for graph in graphs:
            if hashlib.sha256(Path(graph["file"]).read_bytes()).hexdigest() != graph["sha256"]:
                raise ValueError(f"Input hash mismatch: {graph['file']}")
    if args.file:
        graphs = [g for g in graphs if g["file"] in args.file]
        if {g["file"] for g in graphs} != set(args.file):
            raise ValueError("Unknown graph in --file")
    cpus = sorted(os.sched_getaffinity(0))
    settings = [(m, w) for m in args.method for w in (args.workers if m == "esa2026" else [1])]
    if max(w for _, w in settings) > len(cpus):
        raise ValueError("Insufficient available logical CPUs")
    jobs = list(itertools.product(graphs, settings, range(1, args.repetitions + 1)))
    random.Random(42).shuffle(jobs)
    fields = ["file", "method", "workers", "cpus", "repetition", "seed",
              "optimum", "flow", "ms", "status", "detail"]
    os.environ.update(OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1")
    with tempfile.NamedTemporaryFile(mode="w", newline="", dir=args.output.parent,
                                     delete=False) as output:
        writer = csv.DictWriter(output, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        for graph, (method, workers), rep in jobs:
            affinity = ",".join(map(str, cpus[:workers]))
            seed = int(graph["seed"]) * 1000 + rep
            command = ["taskset", "-c", affinity, sys.executable, __file__, "--worker",
                       method, graph["file"], str(workers), str(seed), graph["max_flow"]]
            result = run_process(command, args.timeout)
            writer.writerow(dict(file=graph["file"], method=method, workers=workers,
                                 cpus=affinity, repetition=rep, seed=seed,
                                 optimum=graph["max_flow"], **result))
            output.flush()
    Path(output.name).replace(args.output)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--worker"]:
        method, path, workers, seed, expected = sys.argv[2:]
        worker(method, path, int(workers), int(seed), int(expected))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--method", nargs="+", choices=["chen2022", "chen_rounding", "esa2026"],
                            default=["chen2022", "chen_rounding", "esa2026"])
        parser.add_argument("--workers", nargs="+", type=int, default=[1, 2, 4])
        parser.add_argument("--repetitions", type=int, default=1)
        parser.add_argument("--timeout", type=float, default=60)
        parser.add_argument("--manifest", type=Path, help="Optional certified scale manifest")
        parser.add_argument("--file", action="append", help="Optional manifest path")
        parser.add_argument("--output", type=Path, default=Path("results/directed-modern.csv"))
        args = parser.parse_args()
        if args.repetitions < 1 or args.timeout <= 0 or min(args.workers) < 1:
            parser.error("worker counts, repetitions, and timeout must be positive")
        run(args)
