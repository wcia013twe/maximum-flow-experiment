"""Experimental implementation of ExactFlow in ESA 2026, full version §7.4.

https://arxiv.org/html/2608.12171v1#S7.SS4

The two-stage isolation construction follows Lemma 7.2. For finite integral
inputs we substitute cycle cancellation and successive shortest augmentations
for Orlin's min-cost circulation solver. Repeated min-plus squaring computes
the shortest paths (Lemma 7.3). This component omits the outer Algorithm 2.
"""
from collections import deque
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from math import inf
from random import Random


def _square_rows(matrix, start, stop):
    """Rows of the min-plus product M*M, with exact integer finite entries."""
    result = []
    for row in matrix[start:stop]:
        output = row.copy()  # zero-length diagonal permits keeping shorter paths
        for k, first in enumerate(row):
            if first == inf:
                continue
            for j, second in enumerate(matrix[k]):
                if second != inf:
                    output[j] = min(output[j], first + second)
        result.append(output)
    return result


def _distances(n, adjacency, capacity, cost, target, workers):
    matrix = [[inf] * n for _ in range(n)]
    for u in range(n):
        matrix[u][u] = 0
        for v, e in adjacency[u]:
            if capacity[e]:
                matrix[u][v] = min(matrix[u][v], cost[e])
    length = 1
    while length < n - 1:
        if workers:
            futures = [
                worker.submit(_square_rows, matrix, i*n//len(workers), (i+1)*n//len(workers))
                for i, worker in enumerate(workers)
            ]
            squared = [row for future in futures for row in future.result()]
        else:
            squared = _square_rows(matrix, 0, n)
        if squared == matrix:
            break
        matrix = squared
        length *= 2
    return [row[target] for row in matrix]


def _path(adjacency, capacity, cost, distance, s, t):
    previous = [None] * len(adjacency)
    previous[s] = (s, -1)
    queue = deque([s])
    while queue and previous[t] is None:
        u = queue.popleft()
        for v, e in adjacency[u]:
            if previous[v] is None and capacity[e] and distance[u] == cost[e] + distance[v]:
                previous[v] = u, e
                queue.append(v)
    result = []
    if previous[t] is not None:
        v = t
        while v != s:
            v, e = previous[v]
            result.append(e)
    return result


def _augment(capacity, path, amount):
    amount = min(amount, min(capacity[e] for e in path))
    for e in path:
        capacity[e] -= amount
        capacity[e ^ 1] += amount
    return amount


def _basic(n, edges, flow, s, t):
    # Definition 2.2: partial arcs form an undirected forest separating s,t.
    groups = list(range(n))
    for (u, v, cap), amount in zip(edges, flow):
        if 0 < amount < cap:
            a, b = groups[u], groups[v]
            if a == b:
                return False
            groups = [a if group == b else group for group in groups]
    return groups[s] != groups[t]


def solve(n, edges, s, t, workers=1, *, seed=0):
    """Return (maximum value, directed edge flows). One worker uses no child."""
    if not (0 <= s < n and 0 <= t < n and s != t and isinstance(workers, int) and workers >= 1):
        raise ValueError("Expected valid distinct terminals and a positive worker count")
    edges = list(edges)
    adjacency = [[] for _ in range(n)]
    initial = []
    for i, (u, v, c) in enumerate(edges):
        if not (0 <= u < n and 0 <= v < n and isinstance(c, int) and c >= 0):
            raise ValueError("Expected directed arcs with nonnegative integer capacities")
        adjacency[u].append((v, 2*i))
        adjacency[v].append((u, 2*i+1))
        initial.extend((c, 0))
    # Stage 1: every improving cycle consists of a zero-cost residual s->t
    # path and the implicit unlimited t->s arc of cost -1 (Lemma 7.2).
    residual = initial.copy()
    zero = [0] * len(initial)
    distances = [0] * n
    value = 0
    while path := _path(adjacency, residual, zero, distances, s, t):
        value += _augment(residual, path, inf)
    if not value:
        return 0, [0] * len(edges)

    # Stage 2: solve the fixed-demand min-cost problem under isolation costs.
    # N=max(n,2), gamma=2 gives C=2*m*N^2 (Lemma 7.4).
    rng = Random(seed)
    limit = 2 * len(edges) * n**2
    with ExitStack() as stack:
        # Dedicated processes ensure disjoint row blocks reach different CPUs
        # when the host provides a multi-core affinity mask.
        pool = ([stack.enter_context(ProcessPoolExecutor(1)) for _ in range(min(workers, n))]
                if workers > 1 and n > 2 else [])
        for _ in range(8):
            cost = []
            for _edge in edges:
                c = rng.randint(1, limit)
                cost.extend((c, -c))
            residual = initial.copy()
            remaining = value
            while remaining:
                distances = _distances(n, adjacency, residual, cost, t, pool)
                path = _path(adjacency, residual, cost, distances, s, t)
                if not path:
                    raise ArithmeticError("Could not route the certified demand")
                remaining -= _augment(residual, path, remaining)
            flow = residual[1::2]
            if _basic(n, edges, flow, s, t):
                return value, flow
    raise ArithmeticError("Failed to isolate a basic maximum flow in eight attempts")
