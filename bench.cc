#include "maximum_flow.h"
#include <algorithm>
#include <chrono>
#include <fstream>
#include <iomanip>
#include <limits>
#include <queue>
#include <sstream>
#include <stdexcept>
#include <string>

using Amount = CapacityT;
struct Arc { int u, v; Amount c; };
struct Input { int n = 0, s = -1, t = -1; std::vector<Arc> arcs; };

Input read_graph(const char* file) {
    std::ifstream stream(file);
    Input g;
    int count = -1;
    for (std::string line; std::getline(stream, line);) {
        std::istringstream row(line);
        char tag;
        if (!(row >> tag) || tag == 'c') continue;
        if (tag == 'p') {
            std::string type;
            if (!(row >> type >> g.n >> count) || type != "max") throw std::runtime_error("invalid header");
        } else if (tag == 'n') {
            int id; char role;
            if (!(row >> id >> role) || (role != 's' && role != 't')) throw std::runtime_error("invalid terminal");
            (role == 's' ? g.s : g.t) = id - 1;
        } else {
            Arc a;
            if (tag != 'a' || !(row >> a.u >> a.v >> a.c) || a.u < 1 || a.u > g.n ||
                a.v < 1 || a.v > g.n || a.c <= 0) throw std::runtime_error("invalid arc");
            --a.u; --a.v;
            g.arcs.push_back(a);
        }
    }
    if (g.s < 0 || g.t < 0 || g.s >= g.n || g.t >= g.n || g.s == g.t ||
        count != int(g.arcs.size())) throw std::runtime_error("invalid graph");
    return g;
}

struct EdgeState { int v; Amount cap; };
struct Residual {
    std::vector<std::vector<int>> adj;
    std::vector<EdgeState> edges;
    explicit Residual(const Input& g) : adj(g.n) {
        for (auto [u,v,c] : g.arcs) {
            adj[u].push_back(edges.size()); edges.push_back({v,c});
            adj[v].push_back(edges.size()); edges.push_back({u,0});
        }
    }
    void push(int i, Amount amount) {
        edges[i].cap -= amount;
        edges[i ^ 1].cap += amount;
    }
};

bool dfs(const Residual& r, int u, int t, std::vector<int>& parent) {
    if (u == t) return true;
    for (int i : r.adj[u]) {
        auto [v,cap] = r.edges[i];
        if (!cap || parent[v] != -1) continue;
        parent[v] = i;
        if (dfs(r,v,t,parent)) return true;
    }
    return false;
}

bool bfs(const Residual& r, int s, int t, std::vector<int>& parent) {
    std::queue<int> q;
    q.push(s);
    while (!q.empty()) {
        int u = q.front(); q.pop();
        for (int i : r.adj[u]) {
            auto [v,cap] = r.edges[i];
            if (!cap || parent[v] != -1) continue;
            parent[v] = i;
            if (v == t) return true;
            q.push(v);
        }
    }
    return false;
}

Amount augment(const Input& g, bool breadth_first) {
    Residual r(g);
    Amount total = 0;
    for (;;) {
        std::vector<int> parent(g.n, -1);
        parent[g.s] = -2;
        if (!(breadth_first ? bfs : dfs)(r,g.s,g.t,parent)) return total;
        Amount step = std::numeric_limits<Amount>::max();
        for (int v = g.t; v != g.s; v = r.edges[parent[v]^1].v)
            step = std::min(step,r.edges[parent[v]].cap);
        for (int v = g.t; v != g.s; v = r.edges[parent[v]^1].v)
            r.push(parent[v],step);
        total += step;
    }
}

Amount fifo_push_relabel(const Input& g) {
    Residual r(g);
    std::vector<int> height(g.n), current(g.n);
    std::vector<Amount> excess(g.n);
    std::queue<int> active;
    auto send = [&](int u, int i, Amount delta) {
        int v = r.edges[i].v;
        if (!excess[v] && v != g.s && v != g.t) active.push(v);
        r.push(i,delta);
        excess[u] -= delta; excess[v] += delta;
    };
    height[g.s] = g.n;
    for (int i : r.adj[g.s])
        if (r.edges[i].cap && r.edges[i].v != g.s) send(g.s,i,r.edges[i].cap);
    while (!active.empty()) {
        int u = active.front(); active.pop();
        while (excess[u]) {
            if (current[u] == int(r.adj[u].size())) {
                int low = 2*g.n;
                for (int i : r.adj[u]) if (r.edges[i].cap) low = std::min(low,height[r.edges[i].v]);
                height[u] = low+1;
                current[u] = 0;
                continue;
            }
            int i = r.adj[u][current[u]];
            auto [v,cap] = r.edges[i];
            if (cap && height[u] == height[v]+1) send(u,i,std::min(excess[u],cap));
            else ++current[u];
        }
    }
    return excess[g.t];
}

Amount modern(const Input& g) {
    Graph graph(g.n);
    for (auto [u,v,c] : g.arcs) graph.AddEdge(u,v,c);
    return MaximumFlow(graph,g.s,g.t).first;
}

int main(int argc, char** argv) {
    if (argc != 5) throw std::runtime_error("usage: bench FILE SOLVER BATCH EXPECTED");
    auto g = read_graph(argv[1]);
    std::string solver = argv[2];
    Amount (*solve)(const Input&) = nullptr;
    if (solver == "DFS") solve = [](const Input& x){ return augment(x,false); };
    if (solver == "BFS") solve = [](const Input& x){ return augment(x,true); };
    if (solver == "FIFO") solve = fifo_push_relabel;
    if (solver == "FOCS25") solve = modern;
    int batch = std::stoi(argv[3]);
    if (!solve || batch < 1) throw std::runtime_error("invalid timing configuration");
    Amount expected = std::stoll(argv[4]);
    std::vector<Amount> values(batch);
    auto start = std::chrono::steady_clock::now();
    for (auto& v : values) v = solve(g);
    auto end = std::chrono::steady_clock::now();
    for (auto v : values) if (v != expected) throw std::runtime_error("flow mismatch");
    std::cout << std::setprecision(12)
              << std::chrono::duration<double,std::micro>(end-start).count()/batch
              << ' ' << values[0] << '\n';
}
