"""Verify and time sparse ExactFlow. Use --extend for matched 10k and 100k tiers."""
import argparse
import csv
import fcntl
import hashlib
import os
from concurrent.futures import ProcessPoolExecutor, as_completed
from multiprocessing import Queue
from pathlib import Path
from random import Random
import subprocess
from time import perf_counter

import numpy as np
from scipy.optimize import linprog

from directed_checks import read, verify
from esa2026_sparse import solve


def check_cut(n, edges, s, t, value, flow):
    assert verify(n, edges, s, t, flow, value)
    residual = [[] for _ in range(n)]
    for (u, v, cap), amount in zip(edges, flow):
        if amount < cap:
            residual[u].append(v)
        if amount:
            residual[v].append(u)
    reached = {s}
    stack = [s]
    while stack:
        for v in residual[stack.pop()]:
            if v not in reached:
                reached.add(v)
                stack.append(v)
    assert t not in reached
    assert sum(c for u, v, c in edges if u in reached and v not in reached) == value


def check_small_cost(n, edges, s, t, value, flow, seed):
    rng = Random(seed)
    costs = [rng.randint(1, 2 * len(edges) * n**2) for _ in edges]
    balance = np.zeros((n, len(edges)))
    demand = np.zeros(n)
    demand[s], demand[t] = value, -value
    for i, (u, v, _) in enumerate(edges):
        balance[u, i] += 1
        balance[v, i] -= 1
    result = linprog(costs, A_eq=balance, b_eq=demand,
                     bounds=[(0, cap) for _, _, cap in edges], method="highs")
    assert result.success and abs(result.fun - sum(c*f for c, f in zip(costs, flow))) < 0.01


def trial(item):
    if "sha256" in item:
        if hashlib.sha256(Path(item["file"]).read_bytes()).hexdigest() != item["sha256"]:
            raise ValueError(f"Graph hash mismatch: {item['file']}")
    n, edges, s, t = read(item["file"])
    seed = int(item["seed"])
    start = perf_counter()
    value, flow = solve(n, edges, s, t, seed=seed)
    ms = (perf_counter() - start) * 1000
    check_cut(n, edges, s, t, value, flow)
    if int(item["target"]) == 10:
        check_small_cost(n, edges, s, t, value, flow, seed)
    else:
        assert value == int(item["max_flow"])
    return dict(file=item["file"], target=item["target"], family=item["family"],
                vertices=n, arcs=len(edges), seed=seed, flow=value, ms=round(ms, 3))


def pin_worker(cpus):
    os.sched_setaffinity(0, {cpus.get()})


def publish(output, rows):
    temporary = output.with_suffix(".tmp")
    with temporary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output)


def extend(output):
    with output.open() as stream:
        rows = list(csv.DictReader(stream))
    done = {row["file"] for row in rows}
    with Path("results/matched-manifest.csv").open() as stream:
        jobs = [row for row in csv.DictReader(stream) if int(row["target"]) >= 10000
                and row["file"] not in done]
    cores = sorted(os.sched_getaffinity(0))
    if len(cores) != 2:
        raise ValueError("Pin coordinator to two separate physical cores")
    cpus = Queue()
    for cpu in cores:
        cpus.put(cpu)
    with ProcessPoolExecutor(2, initializer=pin_worker, initargs=(cpus,)) as pool:
        futures = [pool.submit(trial, job) for job in jobs]
        for completed in as_completed(futures):
            row = completed.result()
            rows.append(row)
            publish(output, rows)
            print(row["file"], row["ms"], "ms, verified", flush=True)



def main(output):
    small = Path(".build/sparse-inputs")
    small.mkdir(parents=True, exist_ok=True)
    inputs = []
    for seed in (1, 2, 3):
        path = small / f"rlg_n10_s{seed}.max"
        with path.open("wb") as out:
            subprocess.run([".build/washington", "2", "4", "2", "100", str(seed)],
                           stdout=out, check=True)
        inputs.append(dict(file=path, target=10, family="rlg", seed=seed))
        inputs.append(dict(file=f"graphs/rmf_n12_s{seed}.max", target=10, family="rmf", seed=seed))
    with Path("results/matched-manifest.csv").open() as stream:
        inputs.extend(row for row in csv.DictReader(stream) if int(row["target"]) in (100, 1000))
    rows = []
    for item in inputs:
        rows.append(trial(item))
    if output.exists():
        with output.open() as stream:
            rows.extend(row for row in csv.DictReader(stream) if int(row["target"]) >= 10000)
    publish(output, rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extend", action="store_true")
    options = parser.parse_args()
    output = Path("results/esa2026-sparse.csv")
    with Path(".build/matched-sparse.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if options.extend:
            extend(output)
        else:
            main(output)
