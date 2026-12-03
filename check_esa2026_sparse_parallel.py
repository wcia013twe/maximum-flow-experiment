"""Compare one and four OpenMP workers per graph on matched DIMACS inputs."""
import argparse
import csv
import hashlib
import os
from pathlib import Path
import subprocess
from time import perf_counter


def configure_cores(parser, cpus):
    if len(cpus) != 4 or not set(cpus) <= os.sched_getaffinity(0):
        parser.error("--cpus needs four available logical CPUs")
    topology = Path("/sys/devices/system/cpu")
    sibling_sets = {
        (topology / f"cpu{cpu}/topology/thread_siblings_list").read_text().strip()
        for cpu in cpus
    }
    if len(sibling_sets) != 4:
        parser.error("--cpus must name four distinct physical cores")
    os.sched_setaffinity(0, cpus)
    os.environ.update(
        OMP_PLACES=",".join(f"{{{cpu}}}" for cpu in cpus),
        OMP_PROC_BIND="close",
        OMP_DYNAMIC="FALSE",
        OPENBLAS_NUM_THREADS="1",
    )


def inputs(targets):
    if 10 in targets:
        folder = Path(".build/esa-sparse-parallel-inputs")
        folder.mkdir(parents=True, exist_ok=True)
        for seed in (1, 2, 3):
            rlg = folder / f"rlg_n10_s{seed}.max"
            with rlg.open("wb") as stream:
                subprocess.run([".build/washington", "2", "4", "2", "100", str(seed)],
                               stdout=stream, check=True)
            yield dict(file=rlg, target=10, family="rlg", vertices=10, seed=seed)
            yield dict(file=f"graphs/rmf_n12_s{seed}.max", target=10, family="rmf",
                       vertices=12, seed=seed)
    if targets - {10}:
        with Path("results/matched-manifest.csv").open() as stream:
            for row in csv.DictReader(stream):
                if int(row["target"]) in targets:
                    yield row


def run(args):
    # Affinity and the OpenMP environment must be set before native imports.
    from check_esa2026_sparse import check_cut, check_small_cost
    from directed_checks import read
    from esa2026_sparse import solve_parallel

    # With seed 0, the first path 0-1-3-5 is uniquely cheapest. Routing both
    # units requires undoing its middle arc. Vertex 6 is unreachable from 0.
    reverse_path = [(0, 1, 1), (0, 2, 1), (1, 3, 1), (1, 4, 1), (2, 3, 1),
                    (3, 5, 1), (4, 5, 1), (6, 1, 1)]
    fixtures = [
        (8, reverse_path, 5, 2, [1, 1, 0, 1, 1, 1, 1, 0]),
        (3, [(0, 1, 1), (0, 1, 2), (1, 0, 4), (1, 2, 3)], 2, 3, [1, 2, 0, 3]),
        (4, [(0, 1, 1), (3, 2, 2)], 2, 0, [0, 0]),
    ]
    for workers in args.workers:
        for n, edges, sink, expected, edge_flows in fixtures:
            value, flow = solve_parallel(n, edges, 0, sink, seed=0, workers=workers)
            if (value, flow) != (expected, edge_flows):
                raise ArithmeticError("ExactFlow regression fixture failed")
            check_cut(n, edges, 0, sink, value, flow)
            check_small_cost(n, edges, 0, sink, value, flow, seed=0)

    rows = []
    for graph_index, graph in enumerate(inputs(set(args.targets))):
        path = Path(graph["file"])
        if "sha256" in graph and hashlib.sha256(path.read_bytes()).hexdigest() != graph["sha256"]:
            raise ValueError(f"Graph hash mismatch: {path}")
        n, edges, source, sink = read(path)
        if n != int(graph["vertices"]):
            raise ValueError(f"Unexpected vertex count: {path}")
        seed, target = int(graph["seed"]), int(graph["target"])
        print(f"{path}: starting {args.workers} worker setting(s)", flush=True)
        for repetition in range(1, args.repetitions + 1):
            order = args.workers if (graph_index + repetition) % 2 else args.workers[::-1]
            for position, workers in enumerate(order, 1):
                start = perf_counter()
                value, flow = solve_parallel(n, edges, source, sink, seed=seed, workers=workers)
                elapsed_ms = (perf_counter() - start) * 1000
                check_cut(n, edges, source, sink, value, flow)
                if target == 10:
                    check_small_cost(n, edges, source, sink, value, flow, seed)
                elif value != int(graph["max_flow"]):
                    raise ArithmeticError(f"Reference value mismatch: {path}")
                rows.append(dict(
                    file=path.as_posix(), target=target, family=graph["family"],
                    vertices=n, arcs=len(edges), seed=seed, workers=workers,
                    cpus=",".join(map(str, args.cpus[:workers])), repetition=repetition,
                    order=position, ms=round(elapsed_ms, 6), flow=value, status="verified",
                ))
        if not args.smoke:
            publish(args.output, rows)
        print(f"{path}: {args.repetitions * len(args.workers)} verified solve(s)", flush=True)
    return rows


def publish(output, rows):
    temporary = output.with_suffix(".tmp")
    with temporary.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cpus", required=True, help="four comma-separated Linux CPU IDs")
    parser.add_argument("--targets", type=int, nargs="+", choices=(10, 100, 1000, 10000, 100000),
                        default=[10, 100, 1000])
    parser.add_argument("--workers", type=int, nargs="+", choices=(1, 4), default=[1, 4])
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--output", type=Path, default=Path("results/esa2026-sparse-parallel.csv"))
    parser.add_argument("--smoke", action="store_true", help="verify once without publishing timings")
    args = parser.parse_args()
    try:
        args.cpus = [int(cpu) for cpu in args.cpus.split(",")]
    except ValueError:
        parser.error("--cpus needs four comma-separated integer IDs")
    if args.repetitions < 1:
        parser.error("--repetitions must be positive")
    if args.smoke:
        args.repetitions = 1
    configure_cores(parser, args.cpus)
    if not run(args):
        raise ValueError("No inputs matched the requested tiers")



if __name__ == "__main__":
    main()
