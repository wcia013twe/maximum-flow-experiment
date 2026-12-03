"""Directed edge-list adapter for the pinned ITU partial FOCS 2022 prototype.

Run with Python 3.12.16, NumPy 2.1.3, and OPENBLAS_NUM_THREADS=1.
Import before timing in a fresh worker as upstream uses top-level modules.
"""
import subprocess
import sys
from pathlib import Path


REVISION = "2b136aaa86ece3f5b8ca05964948f25f6027bb03"
_repo = Path(__file__).resolve().parent / ".build" / "chen2022"
if subprocess.check_output(["git", "-C", _repo, "rev-parse", "HEAD"], text=True).strip() != REVISION:
    raise RuntimeError(f"Expected ITU prototype at {REVISION}")
subprocess.run(["git", "-C", _repo, "diff", "--exit-code", "HEAD", "--", "static-algorithm"],
               check=True)
_source = _repo / "static-algorithm"
sys.path.insert(0, str(_source))
try:
    from main import max_flow
finally:
    sys.path.remove(str(_source))


def solve(n, edges, s, t, workers=1):
    """Return upstream value and per-arc flow in the original tail-to-head order."""
    if workers != 1:
        raise ValueError("The ITU prototype uses one worker")
    if not (0 <= s < n and 0 <= t < n and s != t):
        raise ValueError("Expected distinct terminals in the vertex range")
    endpoints, capacities = [], []
    for u, v, capacity in edges:
        endpoints.append((u, v))
        capacities.append(capacity)
    value, flow = max_flow(endpoints, capacities, s, t)
    return value, flow.tolist()
