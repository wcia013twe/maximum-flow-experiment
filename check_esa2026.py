"""Run python3 check_esa2026.py to check the ESA ExactFlow component."""
import itertools
import random
import unittest

from esa2026 import solve


class ExactFlowChecks(unittest.TestCase):
    def check_flow(self, n, edges, workers):
        value, flow = solve(n, edges, 0, n-1, workers, seed=11)
        self.assertEqual(len(edges), len(flow))
        reference = min(sum(c for u, v, c in edges if mask & (1 << u) and not mask & (1 << v))
                        for mask in range(1, 1 << (n-1), 2))
        self.assertEqual(value, reference)
        balance = [0] * n
        support = [[] for _ in range(n)]
        partial = [[] for _ in range(n)]
        # Independently test for cycles in positive support and partial-arc forest.
        for (u, v, c), x in zip(edges, flow):
            self.assertTrue(0 <= x <= c)
            balance[u] -= x
            balance[v] += x
            if x:
                support[u].append(v)
            if 0 < x < c:
                self.assertNotIn(v, reachable(partial, u))
                partial[u].append(v)
                partial[v].append(u)
        self.assertNotIn(n-1, reachable(partial, 0))
        for u in range(n):
            for v in support[u]:
                self.assertNotIn(u, reachable(support, v))
        self.assertEqual(balance, [-value] + [0]*(n-2) + [value])
        return flow

    def test_random_integer_graphs(self):
        rng = random.Random(42)
        for n in range(2, 8):
            for _ in range(5):
                edges = [(u, v, rng.randrange(6)) for u, v in itertools.product(range(n), repeat=2)
                         if rng.random() < .35]
                self.check_flow(n, edges, 1)

    def test_parallel_and_antiparallel_arcs(self):
        graph = [(0, 1, 3), (0, 1, 6), (1, 0, 4), (1, 2, 6), (0, 2, 2),
                 (2, 3, 4), (1, 3, 4), (0, 3, 0), (1, 1, 8)]
        self.assertEqual(self.check_flow(4, graph, 1), self.check_flow(4, graph, 2))


def reachable(graph, source):
    seen = {source}
    queue = [source]
    for u in queue:
        for v in graph[u]:
            if v not in seen:
                seen.add(v)
                queue.append(v)
    return seen


if __name__ == "__main__":
    unittest.main()
