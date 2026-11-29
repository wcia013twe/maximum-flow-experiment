"""Validate the benchmark corpus and emit reference values and file hashes."""
import csv
import hashlib
import sys
from collections import deque
from pathlib import Path


def inspect(path, n):
    rows = [parts for line in path.read_text().splitlines()
            if (parts := line.split()) and parts[0] != "c"]
    header, *records = rows
    arcs = [r for r in records if r[0] == "a"]
    assert header == ["p", "max", str(n), str(len(arcs))]
    terminals = {role: int(v) for tag, v, role in (r for r in records if r[0] == "n")}
    s, t = terminals["s"], terminals["t"]
    assert len(records) == len(arcs) + 2 and 1 <= s <= n and 1 <= t <= n and s != t
    residual = [[0] * (n + 1) for _ in range(n + 1)]
    for _, tail, head, capacity in arcs:
        u, v, cap = int(tail), int(head), int(capacity)
        assert 1 <= u <= n and 1 <= v <= n and cap > 0
        residual[u][v] += cap

    value = 0
    while True:
        parent = {s: s}
        queue = deque([s])
        while queue and t not in parent:
            u = queue.popleft()
            for v, cap in enumerate(residual[u]):
                if cap and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if t not in parent:
            cut = sum(int(cap) for _, u, v, cap in arcs
                      if int(u) in parent and int(v) not in parent)
            assert cut == value and value > 0
            return len(arcs), value
        path_edges = []
        v = t
        while v != s:
            u = parent[v]
            path_edges.append((u, v))
            v = u
        delta = min(residual[u][v] for u, v in path_edges)
        for u, v in path_edges:
            residual[u][v] -= delta
            residual[v][u] += delta
        value += delta


writer = csv.writer(sys.stdout, lineterminator="\n")
writer.writerow(["file", "family", "vertices", "arcs", "seed", "max_flow", "sha256"])
for family in ("rlg", "rmf"):
    for n in (12, 20, 32):
        for seed in range(1, 6):
            path = Path(f"graphs/{family}_n{n}_s{seed}.max")
            arcs, flow = inspect(path, n)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            writer.writerow([path, family, n, arcs, seed, flow, digest])
