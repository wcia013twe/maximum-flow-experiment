"""One feasibility attempt per saved graph using the pinned third-party prototype."""
import csv
import hashlib
import os
import signal
import subprocess
import sys
from pathlib import Path
from time import perf_counter

REVISION = "2b136aaa86ece3f5b8ca05964948f25f6027bb03"
repo = Path(".build/chen2022")
if subprocess.check_output(["git", "-C", repo, "rev-parse", "HEAD"], text=True).strip() != REVISION:
    raise RuntimeError("Expected prototype revision " + REVISION)
subprocess.run(["git", "-C", repo, "diff", "--exit-code", "HEAD", "--", "static-algorithm"], check=True)
os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
os.environ["OPENBLAS_NUM_THREADS"] = "1"
sys.path.insert(0, str((repo / "static-algorithm").resolve()))
from main import max_flow


def timed_out(*_):
    raise TimeoutError("60-second solve limit")


def attempt(row):
    path = Path(row["file"])
    if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError(f"Input hash mismatch: {path}")
    edges, capacities, terminals = [], [], {}
    for line in path.read_text().splitlines():
        fields = line.split()
        if fields[:1] == ["n"]:
            terminals[fields[2]] = int(fields[1]) - 1
        elif fields[:1] == ["a"]:
            u, v, cap = map(int, fields[1:])
            edges.append((u-1, v-1))
            capacities.append(cap)
    s, t = terminals["s"], terminals["t"]
    signal.alarm(60)
    start = perf_counter()
    try:
        value, flow = max_flow(edges, capacities, s, t)
    except (ArithmeticError, AssertionError, ValueError, TimeoutError) as exc:
        return ["timeout" if isinstance(exc, TimeoutError) else "error", "", "",
                type(exc).__name__ + ": " + str(exc)]
    finally:
        signal.alarm(0)
    seconds = perf_counter() - start
    balance = [0] * int(row["vertices"])
    feasible = len(flow) == len(edges)
    for (u, v), cap, x in zip(edges, capacities, flow):
        feasible &= bool(0 <= x <= cap and x == int(x))
        balance[u] -= x
        balance[v] += x
    feasible &= all(net == (value if i == t else -value if i == s else 0)
                    for i, net in enumerate(balance))
    if not feasible or value != int(row["max_flow"]):
        return ["incorrect", value, "", "Returned flow failed the feasibility or optimum check"]
    return ["verified", value, f"{seconds:.6f}", ""]


signal.signal(signal.SIGALRM, timed_out)
with open("manifest.csv") as source, open("results/chen-prototype.tmp", "w") as output:
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["file", "reference_flow", "status", "returned_flow", "verified_seconds", "detail"])
    for graph in csv.DictReader(source):
        result = attempt(graph)
        writer.writerow([graph["file"], graph["max_flow"], *result])
        output.flush()
        print(graph["file"], result[0], flush=True)
Path("results/chen-prototype.tmp").replace("results/chen-prototype.csv")
