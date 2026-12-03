#include <algorithm>
#include <atomic>
#include <cstdint>
#include <limits>
#include <set>
#include <utility>
#include <vector>

#include <omp.h>

namespace {

using Amount = std::int64_t;
using Wide = __int128;
constexpr Amount infinity = std::numeric_limits<Amount>::max();

enum Status { success, invalid_input, overflow, unreachable, internal_error };

struct Arc {
    int head;
    Amount capacity;
    Amount cost;
};

int min_cost(int n, int m, const int* tails, const int* heads,
             const Amount* capacities, const Amount* costs, int source, int sink,
             Amount remaining, int workers, Amount* flows, Amount* potentials,
             int* actual_threads) {
    std::vector<Arc> arcs;
    arcs.reserve(2 * m);
    std::vector<std::vector<int>> outgoing(n);
    Amount max_cost = 0;
    for (int i = 0; i < m; ++i) {
        const int u = tails[i], v = heads[i];
        const Amount capacity = capacities[i], cost = costs[i];
        if (u < 0 || u >= n || v < 0 || v >= n || capacity < 0 || cost < 0) {
            return invalid_input;
        }
        outgoing[u].push_back(2 * i);
        outgoing[v].push_back(2 * i + 1);
        arcs.push_back({v, capacity, cost});
        arcs.push_back({u, 0, -cost});
        max_cost = std::max(max_cost, cost);
    }

    // One pending entry per vertex bounds the queue even during repeated relaxation.
    const Amount bucket_width = std::max<Amount>(1, max_cost / 4);
    std::set<std::pair<Amount, int>> pending;
    std::vector<std::atomic<Amount>> distance(n);
    std::vector<Amount> published(n);
    std::vector<Amount> frontier_distance(n);
    std::vector<unsigned char> queued(n);
    std::vector<int> active_arcs, changed(n), traversal, predecessor(n);
    active_arcs.reserve(arcs.size());
    traversal.reserve(n);

    std::atomic<int> changed_count{0};
    std::atomic<bool> saw_overflow{false};
    std::atomic<bool> negative_reduced_cost{false};
    int status = success;
    bool finished = false;
    bool search_done = false;
    std::fill_n(potentials, n, 0);

    #pragma omp parallel num_threads(workers)
    {
        #pragma omp single
        {
            *actual_threads = omp_get_num_threads();
            if (*actual_threads != workers) {
                status = internal_error;
            }
        }

        for (;;) {
            #pragma omp single
            {
                if (remaining != 0 && status == success) {
                    try {
                        pending.clear();
                        pending.emplace(0, source);
                    } catch (...) {
                        status = internal_error;
                    }
                }
                finished = (remaining == 0 || status != success);
                saw_overflow.store(false, std::memory_order_relaxed);
                negative_reduced_cost.store(false, std::memory_order_relaxed);
            }
            if (finished) {
                break;
            }

            #pragma omp for schedule(static)
            for (int v = 0; v < n; ++v) {
                const Amount label = v == source ? 0 : infinity;
                distance[v].store(label, std::memory_order_relaxed);
                published[v] = label;
                queued[v] = (v == source);
            }

            for (;;) {
                #pragma omp single
                {
                    active_arcs.clear();
                    // Nonnegative costs make the sink exact once all smaller
                    // labels have been propagated, including within its bucket.
                    search_done = status != success || pending.empty() ||
                                  pending.begin()->first >= published[sink];
                    if (!search_done) {
                        const Amount bucket = pending.begin()->first / bucket_width;
                        while (!pending.empty() &&
                               pending.begin()->first / bucket_width == bucket &&
                               pending.begin()->first < published[sink]) {
                            const auto [label, u] = *pending.begin();
                            pending.erase(pending.begin());
                            queued[u] = false;
                            frontier_distance[u] = label;
                            active_arcs.insert(active_arcs.end(),
                                               outgoing[u].begin(), outgoing[u].end());
                        }
                        changed_count.store(0, std::memory_order_relaxed);
                    }
                }
                if (search_done) {
                    break;
                }

                #pragma omp for schedule(static)
                for (int i = 0; i < static_cast<int>(active_arcs.size()); ++i) {
                    const int edge = active_arcs[i];
                    const auto& arc = arcs[edge];
                    if (arc.capacity == 0) {
                        continue;
                    }
                    const int u = arcs[edge ^ 1].head, v = arc.head;
                    const Wide reduced = Wide(arc.cost) + potentials[u] - potentials[v];
                    if (reduced < 0) {
                        negative_reduced_cost.store(true, std::memory_order_relaxed);
                        continue;
                    }
                    const Wide candidate = Wide(frontier_distance[u]) + reduced;
                    if (candidate >= infinity) {
                        saw_overflow.store(true, std::memory_order_relaxed);
                        continue;
                    }
                    Amount old = distance[v].load(std::memory_order_relaxed);
                    while (candidate < old) {
                        if (distance[v].compare_exchange_weak(old, static_cast<Amount>(candidate),
                                                              std::memory_order_relaxed)) {
                            if (old == published[v]) {
                                // Only the first change of each vertex claims a slot.
                                const int slot = changed_count.fetch_add(1, std::memory_order_relaxed);
                                changed[slot] = v;
                            }
                            break;
                        }
                    }
                }

                #pragma omp single
                {
                    if (negative_reduced_cost.load(std::memory_order_relaxed)) {
                        status = internal_error;
                    } else {
                        try {
                            for (int i = 0; i < changed_count.load(std::memory_order_relaxed); ++i) {
                                const int v = changed[i];
                                if (queued[v]) {
                                    pending.erase({published[v], v});
                                }
                                published[v] = distance[v].load(std::memory_order_relaxed);
                                pending.emplace(published[v], v);
                                queued[v] = true;
                            }
                        } catch (...) {
                            status = internal_error;
                        }
                    }
                }
            }

            #pragma omp single
            {
                const Amount sink_distance = published[sink];
                if (status == success && sink_distance == infinity) {
                    status = saw_overflow.load(std::memory_order_relaxed) ? overflow : unreachable;
                }
                if (status == success) {
                    // Clipping even unreachable labels preserves a global dual certificate.
                    for (int v = 0; v < n; ++v) {
                        const Amount shift = std::min(published[v], sink_distance);
                        if (potentials[v] > infinity - shift) {
                            status = overflow;
                            break;
                        }
                        potentials[v] += shift;
                    }
                }
                if (status == success) {
                    // Tight arcs can have zero-cost cycles. BFS ensures a simple path.
                    std::fill(predecessor.begin(), predecessor.end(), -1);
                    traversal.clear();
                    traversal.push_back(source);
                    predecessor[source] = -2;
                    for (std::size_t i = 0; i < traversal.size() && predecessor[sink] == -1; ++i) {
                        const int u = traversal[i];
                        for (int edge : outgoing[u]) {
                            const auto& arc = arcs[edge];
                            if (arc.capacity > 0 && predecessor[arc.head] == -1 &&
                                Wide(arc.cost) + potentials[u] == potentials[arc.head]) {
                                predecessor[arc.head] = edge;
                                traversal.push_back(arc.head);
                            }
                        }
                    }
                    if (predecessor[sink] == -1) {
                        status = internal_error;
                    } else {
                        Amount delta = remaining;
                        for (int v = sink; v != source;) {
                            const int edge = predecessor[v];
                            delta = std::min(delta, arcs[edge].capacity);
                            v = arcs[edge ^ 1].head;
                        }
                        for (int v = sink; v != source;) {
                            const int edge = predecessor[v];
                            arcs[edge].capacity -= delta;
                            arcs[edge ^ 1].capacity += delta;
                            v = arcs[edge ^ 1].head;
                        }
                        remaining -= delta;
                    }
                }
            }
        }
    }

    if (status == success) {
        for (int i = 0; i < m; ++i) {
            flows[i] = arcs[2 * i + 1].capacity;
        }
    }
    return status;
}

} // namespace

extern "C" int esa2026_min_cost(int n, int m, const int* tails, const int* heads,
                               const Amount* capacities, const Amount* costs,
                               int source, int sink, Amount value, int workers,
                               Amount* flows, Amount* potentials, int* actual_threads) {
    if (!actual_threads) {
        return invalid_input;
    }
    *actual_threads = 0;
    if (n < 2 || m < 0 || m > std::numeric_limits<int>::max() / 2 ||
        source < 0 || source >= n || sink < 0 || sink >= n || source == sink ||
        value < 0 || workers < 1 || !potentials ||
        (m > 0 && (!tails || !heads || !capacities || !costs || !flows))) {
        return invalid_input;
    }
    try {
        return min_cost(n, m, tails, heads, capacities, costs, source, sink,
                        value, workers, flows, potentials, actual_threads);
    } catch (...) {
        return internal_error;
    }
}
