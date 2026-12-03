"""Sparse variants of ESA 2026 ExactFlow (Lemma 7.2)."""
from ctypes import CDLL, POINTER, byref, c_int, c_int64
from functools import lru_cache
from heapq import heappop, heappush
from pathlib import Path
from random import Random

from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import maximum_flow

from directed_checks import verify


def _basic(n, edges, flow, s, t):
    # Definition 2.2 also requires the partial-arc forest to separate s and t.
    parent = list(range(n))

    def root(v):
        while parent[v] != v:
            parent[v] = parent[parent[v]]
            v = parent[v]
        return v

    for (u, v, capacity), amount in zip(edges, flow):
        if 0 < amount < capacity:
            a, b = root(u), root(v)
            if a == b:
                return False
            parent[a] = b
    return root(s) != root(t)


def _min_cost(adjacency, head, residual, costs, s, t, remaining):
    n = len(adjacency)
    potential = [0] * n
    while remaining:
        distance = [float("inf")] * n
        previous = [-1] * n
        distance[s] = 0
        queue = [(0, s)]
        while queue:
            d, u = heappop(queue)
            if d != distance[u]:
                continue
            for edge in adjacency[u]:
                if residual[edge] == 0:
                    continue
                v = head[edge]
                reduced = costs[edge] + potential[u] - potential[v]
                if reduced < 0:
                    raise ArithmeticError("Negative reduced cost on a reachable arc")
                candidate = d + reduced
                if candidate < distance[v]:
                    distance[v] = candidate
                    previous[v] = edge
                    heappush(queue, (candidate, v))
        if previous[t] == -1:
            raise ArithmeticError("Could not route the fixed demand")
        for v, d in enumerate(distance):
            if d != float("inf"):
                potential[v] += d
        path = []
        v = t
        while v != s:
            edge = previous[v]
            path.append(edge)
            v = head[edge ^ 1]
        delta = min(remaining, min(residual[edge] for edge in path))
        for edge in path:
            residual[edge] -= delta
            residual[edge ^ 1] += delta
        remaining -= delta
    return residual[1::2]


def _maximum_value(n, edges, s, t):
    if not (0 <= s < n and 0 <= t < n and s != t):
        raise ValueError("Expected distinct valid terminals")
    if any(not (0 <= u < n and 0 <= v < n and isinstance(c, int) and c >= 0)
           for u, v, c in edges):
        raise ValueError("Expected valid arcs with nonnegative integer capacities")
    if not edges:
        return 0
    # Bound the capacities, parallel sums and flow value for SciPy's backend.
    if sum(c for _, _, c in edges) >= 2**31:
        raise ValueError("Total capacity exceeds the sparse Dinic backend's integer range")
    tails, heads, capacities = zip(*edges)
    graph = coo_matrix((capacities, (tails, heads)), shape=(n, n)).tocsr()
    # Stage 1: the min-cost circulation's sole negative arc is the t->s
    # return arc. Maximizing its flow is equivalent to solving s->t max flow.
    return int(maximum_flow(graph, s, t, method="dinic").flow_value)


def _isolation_costs(n, m, seed):
    # Lemma 7.4 with N=n and gamma=2.
    rng = Random(seed)
    limit = 2 * m * n**2
    for _ in range(8):
        yield [rng.randint(1, limit) for _ in range(m)]


def solve(n, edges, s, t, *, seed=0):
    """Return the max-flow value and arc flows in input order."""
    edges = list(edges)
    value = _maximum_value(n, edges, s, t)
    if not value:
        return value, [0] * len(edges)

    adjacency = [[] for _ in range(n)]
    head, initial = [], []
    for i, (u, v, cap) in enumerate(edges):
        adjacency[u].append(2 * i)
        adjacency[v].append(2 * i + 1)
        head.extend((v, u))
        initial.extend((cap, 0))

    for isolation in _isolation_costs(n, len(edges), seed):
        costs = []
        for cost in isolation:
            costs.extend((cost, -cost))
        flow = _min_cost(adjacency, head, initial.copy(), costs, s, t, value)
        if _basic(n, edges, flow, s, t):
            return value, flow
    raise ArithmeticError("Failed to isolate a basic maximum flow in eight attempts")


@lru_cache(maxsize=1)
def _parallel_backend():
    path = Path(__file__).resolve().parent / ".build" / "esa2026_sparse_parallel.so"
    try:
        kernel = CDLL(str(path)).esa2026_min_cost
    except OSError as exc:
        raise RuntimeError(
            "Build the native backend with: mkdir -p .build && "
            "g++ -std=c++17 -O3 -fopenmp -shared -fPIC "
            "esa2026_sparse_parallel.cc -o .build/esa2026_sparse_parallel.so"
        ) from exc
    int_ptr = POINTER(c_int)
    wide_ptr = POINTER(c_int64)
    kernel.argtypes = [c_int, c_int, int_ptr, int_ptr, wide_ptr, wide_ptr,
                       c_int, c_int, c_int64, c_int, wide_ptr, wide_ptr, int_ptr]
    kernel.restype = c_int
    return kernel


def _check_min_cost(edges, flow, costs, potentials):
    # A feasible flow and these inequalities certify exact minimum cost.
    for (u, v, capacity), amount, cost in zip(edges, flow, costs):
        reduced = cost + potentials[u] - potentials[v]
        if (not 0 <= amount <= capacity
                or (amount < capacity and reduced < 0)
                or (amount > 0 and reduced > 0)):
            raise ArithmeticError("Invalid minimum-cost residual certificate")


def solve_parallel(n, edges, s, t, *, seed=0, workers=4):
    """Run sparse ExactFlow with one OpenMP team on one input graph."""
    if not isinstance(workers, int) or isinstance(workers, bool) or not 1 <= workers < 2**31:
        raise ValueError("Expected a positive native worker count")
    edges = list(edges)
    m = len(edges)
    if n >= 2**31 or m >= 2**30 or 2 * m * n**2 >= 2**63:
        raise ValueError("Graph exceeds the native index or isolation-cost range")
    value = _maximum_value(n, edges, s, t)
    if not value:
        return value, [0] * m

    kernel = _parallel_backend()
    u, v, capacity = zip(*edges)
    tails = (c_int * m)(*u)
    heads = (c_int * m)(*v)
    capacities = (c_int64 * m)(*capacity)
    flow_buffer = (c_int64 * m)()
    potentials = (c_int64 * n)()
    actual_threads = c_int()
    for costs in _isolation_costs(n, m, seed):
        status = kernel(n, m, tails, heads, capacities, (c_int64 * m)(*costs),
                        s, t, value, workers, flow_buffer, potentials, byref(actual_threads))
        if actual_threads.value and actual_threads.value != workers:
            raise RuntimeError(f"Requested {workers} OpenMP threads, got {actual_threads.value}")
        if status:
            reason = {1: "invalid input", 2: "integer overflow",
                      3: "fixed demand is unreachable", 4: "internal error"}.get(status, status)
            raise ArithmeticError(f"Native min-cost solver failed: {reason}")
        flow = list(flow_buffer)
        if not verify(n, edges, s, t, flow, value):
            raise ArithmeticError("Native min-cost solver returned an infeasible flow")
        _check_min_cost(edges, flow, costs, potentials)
        if _basic(n, edges, flow, s, t):
            return value, flow
    raise ArithmeticError("Failed to isolate a basic maximum flow in eight attempts")
