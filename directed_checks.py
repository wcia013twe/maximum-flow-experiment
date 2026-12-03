"""Directed DIMACS input and certificate checks for the exact-flow experiments."""
import csv
import io
import subprocess
import sys
from pathlib import Path

# This reader returns arc triples in file order and preserves their orientation.
from undirected_inputs import read


def verify(n, edges, s, t, flow, value):
    """Check exact bounds and balances for an edge flow on the parsed graph.

    Compare value separately with the graph's certified optimum for optimality.
    """
    if len(edges) != len(flow) or not 0 <= s < n or not 0 <= t < n or s == t:
        return False
    if not value >= 0:
        return False
    balance = [0] * n
    for (u, v, capacity), amount in zip(edges, flow):
        if not (0 <= u < n and 0 <= v < n and 0 <= amount <= capacity):
            return False
        balance[u] -= amount
        balance[v] += amount
    balance[s] += value
    balance[t] -= value
    return all(net == 0 for net in balance)


def check_manifest(root=None):
    """Regenerate the hashes, max-flow/min-cut checks and metadata for the corpus."""
    root = Path(root) if root is not None else Path(__file__).resolve().parent
    regenerated = subprocess.check_output(
        [sys.executable, "manifest.py"], cwd=root, text=True)
    with (root / "manifest.csv").open(newline="") as stream:
        saved = list(csv.DictReader(stream))
    if list(csv.DictReader(io.StringIO(regenerated))) != saved:
        raise ValueError("DIMACS reference values, metadata or file hashes differ")
    return saved


def _small_min_cut(n, edges, s, t):
    free = [v for v in range(n) if v not in (s, t)]
    best = sum(c for _, _, c in edges)
    for mask in range(1 << len(free)):
        side = {s} | {v for i, v in enumerate(free) if mask & (1 << i)}
        cost = sum(c for u, v, c in edges if u in side and v not in side)
        best = min(best, cost)
    return best


if __name__ == "__main__":
    edges = [(0, 1, 2), (1, 0, 9), (0, 1, 3), (1, 2, 4), (1, 1, 7)]
    assert verify(3, edges, 0, 2, [2, 1, 3, 4, 6], 4)
    assert not verify(3, edges, 0, 2, [1, -1, 2, 4, 0], 4)
    assert not verify(3, edges, 0, 2, [3, 1, 2, 4, 0], 4)
    assert not verify(3, edges, 0, 2, [2, 0, 3, 4, 0], 4)
    assert not verify(3, edges, 0, 2, [2, 1, 3, 4, 0], 5)
    assert _small_min_cut(3, edges, 0, 2) == 4
    assert _small_min_cut(3, edges, 2, 0) == 0
    root = Path(__file__).resolve().parent
    rows = check_manifest(root)
    small = [row for row in rows if int(row["vertices"]) == 12]
    for row in small:
        assert _small_min_cut(*read(root / row["file"])) == int(row["max_flow"])
    print(f"Verified {len(rows)} manifest rows and enumerated all cuts on {len(small)} graphs.")
