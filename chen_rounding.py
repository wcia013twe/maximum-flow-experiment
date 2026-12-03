"""FOCS 2022, Lemma 4.11 isolation and rounding component with SciPy HiGHS-IPM.

HiGHS supplies the numerical LP solution (including its usual crossover);
this replaces Chen et al.'s entire interior-point solver and dynamic oracle.
We do not assume a numerical objective-gap tolerance implies the lemma's
1/(12 m^3 U^3) bound. Integer primal, residual min-cut and perturbed-cost
certificates check every rounded result. This tests the combined pipeline.
"""
import math
import random
from numbers import Integral

from scipy.optimize import linprog
from scipy.sparse import coo_matrix


def _certified(n, arcs, costs, flow, s, t):
    balance = [0] * n
    residual = []
    for (u, v, cap), cost, amount in zip(arcs, costs, flow):
        if not 0 <= amount <= cap:
            return False
        balance[u] -= amount
        balance[v] += amount
        if amount < cap:
            residual.append((u, v, cost))
        if amount:
            residual.append((v, u, -cost))
    if any(balance):
        return False
    # Reachability in the original graph excludes the artificial return arc.
    adjacency = [[] for _ in range(n)]
    for (u, v, cap), amount in zip(arcs[:-1], flow[:-1]):
        if amount < cap:
            adjacency[u].append(v)
        if amount:
            adjacency[v].append(u)
    seen, todo = {s}, [s]
    while todo:
        for v in adjacency[todo.pop()]:
            if v not in seen:
                seen.add(v)
                todo.append(v)
    cut = sum(cap for u, v, cap in arcs[:-1] if u in seen and v not in seen)
    if t in seen or cut != flow[-1]:
        return False
    # Exact negative-cycle check certifies perturbed circulation optimality.
    distance = [0] * n
    for _ in range(n):
        changed = False
        for u, v, cost in residual:
            if distance[u] + cost < distance[v]:
                distance[v] = distance[u] + cost
                changed = True
        if not changed:
            return True
    return False


def solve(n, edges, s, t, workers=1, *, seed=0):
    """Return exact directed max-flow value and integer flows in input order."""
    if workers != 1 or not (0 <= s < n and 0 <= t < n and s != t):
        raise ValueError("Expected distinct valid terminals and one worker")
    arcs = []
    for u, v, cap in edges:
        if not (0 <= u < n and 0 <= v < n and isinstance(cap, Integral) and cap >= 0):
            raise ValueError("Expected valid arcs with nonnegative integral capacities")
        arcs.append((u, v, int(cap)))
    upper = sum(cap for u, v, cap in arcs if u == s and v != s)
    arcs.append((t, s, upper))
    m = len(arcs)
    U = max(1, max(cap for _, _, cap in arcs))
    scale = 4 * m**2 * U**2
    # Large objectives are used only to propose a flow; acceptance still uses
    # the unscaled exact integer costs in _certified.
    divisor = 1 << max(0, scale.bit_length() - 30) if scale > 2**53 else 1
    rows, cols, data = [], [], []
    for j, (u, v, _) in enumerate(arcs):
        rows.extend((u, v))
        cols.extend((j, j))
        data.extend((-1, 1))
    incidence = coo_matrix((data, (rows, cols)), shape=(n, m)).tocsc()
    bounds = [(0, cap) for _, _, cap in arcs]
    rng = random.Random(seed)
    for _ in range(4):
        costs = [rng.randint(1, 2 * m * U) for _ in arcs]
        costs[-1] -= scale
        numerical_costs = costs if divisor == 1 else [c / divisor for c in costs]
        result = linprog(numerical_costs, A_eq=incidence, b_eq=[0] * n, bounds=bounds,
                         method="highs-ipm")
        if result.success and all(math.isfinite(x) for x in result.x):
            flow = [round(float(x)) for x in result.x]
            if _certified(n, arcs, costs, flow, s, t):
                return flow[-1], flow[:-1]
    raise ArithmeticError(f"Four isolation trials failed certification (seed={seed})")
