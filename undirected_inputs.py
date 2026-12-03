"""Treat each DIMACS arc as one undirected edge, preserving order and multiplicity."""
import math
from collections import defaultdict, deque
from pathlib import Path


def read(path):
    rows = [fields for line in Path(path).read_text().splitlines()
            if (fields := line.split()) and fields[0] != "c"]
    tag, kind, vertices, count = rows[0]
    n = int(vertices)
    if (tag, kind) != ("p", "max") or n < 2:
        raise ValueError("Expected a DIMACS maximum-flow header")
    terminals, edges = {}, []
    for tag, *fields in rows[1:]:
        if tag == "a":
            u, v, capacity = map(int, fields)
            if not (1 <= u <= n and 1 <= v <= n and capacity >= 0):
                raise ValueError("Invalid arc")
            edges.append((u - 1, v - 1, capacity))
        elif tag == "n":
            vertex, role = fields
            if role not in ("s", "t") or role in terminals or not 1 <= int(vertex) <= n:
                raise ValueError("Invalid terminal")
            terminals[role] = int(vertex) - 1
        else:
            raise ValueError(f"Unknown DIMACS record {tag}")
    if len(edges) != int(count) or len(set(terminals.values())) != 2:
        raise ValueError("Arc count or terminals do not match graph")
    return n, edges, terminals["s"], terminals["t"]


def optimum(n, edges, s, t):
    """Compute the exact value using symmetric capacities and verify a matching cut."""
    residual = [defaultdict(int) for _ in range(n)]
    for u, v, cap in edges:
        residual[u][v] += cap
        residual[v][u] += cap
    value = 0
    while True:
        parent = {s: s}
        queue = deque([s])
        while queue and t not in parent:
            u = queue.popleft()
            for v, cap in residual[u].items():
                if cap > 0 and v not in parent:
                    parent[v] = u
                    queue.append(v)
        if t not in parent:
            cut = sum(c for u, v, c in edges if (u in parent) != (v in parent))
            if cut != value:
                raise AssertionError("Undirected flow and cut disagree")
            return value
        path = []
        v = t
        while v != s:
            u = parent[v]
            path.append((u, v))
            v = u
        delta = min(residual[u][v] for u, v in path)
        for u, v in path:
            residual[u][v] -= delta
            residual[v][u] += delta
        value += delta


def verify(n, edges, s, t, flow, value):
    """Check signed per-edge flow, using an absolute tolerance of 1e-7 units."""
    tolerance = 1e-7
    if len(flow) != len(edges) or not math.isfinite(value) or value < -tolerance:
        return False
    balance = [0.0] * n
    for (u, v, cap), amount in zip(edges, flow):
        if not math.isfinite(amount) or abs(amount) > cap + tolerance:
            return False
        balance[u] -= amount
        balance[v] += amount
    balance[s] += value
    balance[t] -= value
    return all(abs(net) <= tolerance for net in balance)


def _enumerate_cuts(n, edges, s, t):
    free = [v for v in range(n) if v not in (s, t)]
    best = None
    for mask in range(1 << len(free)):
        side = {s} | {v for i, v in enumerate(free) if mask & (1 << i)}
        cost = sum(c for u, v, c in edges if (u in side) != (v in side))
        if best is None or cost < best:
            best = cost
    return best


if __name__ == "__main__":
    edges = [(0, 1, 2), (1, 0, 3), (1, 2, 4), (1, 1, 10)]
    assert optimum(3, edges, 0, 2) == _enumerate_cuts(3, edges, 0, 2) == 4
    assert verify(3, edges, 0, 2, [2, -2, 4, 0], 4)
    for invalid in ([2, -1, 4, 0], [3, -1, 4, 0], [math.nan, -2, 4, 0], []):
        assert not verify(3, edges, 0, 2, invalid, 4)
    files = sorted((Path(__file__).parent / "graphs").glob("*_n12_*.max"))
    assert len(files) == 10
    for path in files:
        graph = read(path)
        assert optimum(*graph) == _enumerate_cuts(*graph), path
    print("Exhaustive min-cut checks passed on all ten 12-vertex inputs.")
