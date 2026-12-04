// Main search phase only. Opening, emergency search and root widening keep their budgets.
namespace virtualBatch {
struct Edge {
    int parent, child, row, col;
    float ownBefore, otherBefore;
};
struct Path {
    Edge edges[128];
    int depth, leaf;
    bool newLeaf;
};

bool reserve(Path& path) {
    int index = 0;
    path.depth = 0;
    path.newLeaf = false;
    while (path.depth < 128) {
        N& node = 剈[index];
        if (node.匿) break;
        if (!node.k[0]) {
            alignas(64) float features[剁], logits[98];
            卻(node.g, 0, features);
            NET.劻(features, logits, nullptr);
            剽(node, path.depth, logits);
        }
        if (!node.k[0] || !node.k[1]) break;
        float q = (path.depth ? T.y : T.x) * sqrtf(node.n);
        int row = 匆(node, 0, q), col = 匆(node, 1, q);
        if (node.勌 < 0) {
            int length = node.k[0] * node.k[1];
            if (到 + length > 刭) return false;
            node.勌 = 到;
            std::fill_n(刮 + 到, length, -1);
            到 += length;
        }
        int& child = 刮[node.勌 + row * node.k[1] + col];
        if (child >= 0 && !剈[child].n) return false;
        if (child < 0) {
            if (剜 == 刃) return false;
            child = 剜++;
            N& next = 剈[child];
            next.匿 = 匯(node.g, next.g, node.o, node.c[0][row].a, node.c[1][col].a);
            next.n = 0; // Reserved until all virtual visits in this batch are removed.
            next.勌 = -1;
            next.r = next.匿 && next.g.卷 != 刐 ? (next.g.卷 ? -1.f : 1.f) : 0.f;
            next.v = 0;
            next.k[0] = next.k[1] = 0;
            path.newLeaf = true;
        }
        Edge& edge = path.edges[path.depth++];
        edge.parent = index;
        edge.child = child;
        edge.row = row;
        edge.col = col;
        index = child;
        if (path.newLeaf || 剈[index].匿) break;
    }
    path.leaf = index;
    for (int i = 0; i < path.depth; ++i) {
        Edge& e = path.edges[i];
        N& node = 剈[e.parent];
        A& own = node.c[0][e.row];
        A& other = node.c[1][e.col];
        e.ownBefore = own.W;
        e.otherBefore = other.W;
        ++node.n; ++own.N; ++other.N;
        own.W -= 1.f;
        other.W -= 1.f;
    }
    return true;
}

void undo(Path& path) {
    for (int i = path.depth - 1; i >= 0; --i) {
        const Edge& e = path.edges[i];
        N& node = 剈[e.parent];
        A& own = node.c[0][e.row];
        A& other = node.c[1][e.col];
        --node.n; --own.N; --other.N;
        own.W = e.ownBefore;
        other.W = e.otherBefore;
    }
}

void backprop(const Path& path) {
    float v = 剈[path.leaf].v;
    for (int i = path.depth - 1; i >= 0; --i) {
        const Edge& e = path.edges[i];
        N& node = 剈[e.parent];
        v = 剈[e.child].r + T.g * v;
        A& own = node.c[0][e.row];
        A& other = node.c[1][e.col];
        ++node.n; ++own.N; ++other.N;
        own.W += v; other.W -= v;
    }
}

void finishFour(Path (&paths)[4]) {
    勯::batch4::Rows inputs;
    int orders[4][4];
    float logits[4][98], values[4];
    bool policy = false;
    for (int b = 0; b < 4; ++b) {
        const auto& p = paths[b];
        policy |= p.depth == 1 || !(p.depth & 1);
        卻(剈[p.leaf].g, p.depth & 1, inputs.data[b], orders[b]);
    }
    勯::batch4::evaluate(NET, inputs, policy ? logits : nullptr, values);
    for (int b = 0; b < 4; ++b) {
        const auto& p = paths[b];
        N& node = 剈[p.leaf];
        node.n = 1;
        node.v = p.depth & 1 ? -values[b] : values[b];
        if (p.depth & 1) {
            std::swap(orders[b][0], orders[b][2]);
            std::swap(orders[b][1], orders[b][3]);
        }
        std::copy_n(orders[b], 4, node.o);
        const auto* timers = node.g.凇;
        if (std::min(timers[0], timers[1]) <= 22) {
            int a = 劜(node.g, 0), c = 劜(node.g, 1);
            if (a | c) node.v = .98f * (a != c ? c-a : (timers[0]>timers[1])-(timers[0]<timers[1]));
        }
        if (!(p.depth & 1)) 剽(node, p.depth, logits[b], logits[b] + 49);
        else if (p.depth == 1) 剽(node, 1, logits[b] + 49, logits[b]);
#ifdef C1_CHECK_LEAVES
        N oracle{};
        oracle.g = node.g;
        劲(oracle, p.depth);
        if (memcmp(&oracle.v, &node.v, sizeof(float)) || memcmp(oracle.o, node.o, 4) ||
            memcmp(oracle.k, node.k, 2)) abort();
        for (int team = 0; team < 2; ++team)
            if (memcmp(oracle.c[team], node.c[team], node.k[team] * sizeof(A))) abort();
#endif
    }
}

#ifdef C1_TRACE
int fullGroups, scalarLeaves, visits;
#endif
bool step() {
    Path paths[4];
    int n = 0, need = 0;
    while (n < 4 && reserve(paths[n])) {
        need += paths[n].newLeaf && !剈[paths[n].leaf].匿;
        ++n;
    }
    if (!n) return false;
    for (int i = n - 1; i >= 0; --i) undo(paths[i]);
    if (need == 4) finishFour(paths);
    else for (int i = 0; i < n; ++i) {
        if (!paths[i].newLeaf) continue;
        N& node = 剈[paths[i].leaf];
        node.n = 1;
        if (!node.匿) 劲(node, paths[i].depth);
    }
    for (int i = 0; i < n; ++i) backprop(paths[i]);
#ifdef C1_TRACE
    visits += n;
    fullGroups += need == 4;
    scalarLeaves += need == 4 ? 0 : need;
#endif
    return true;
}
} // namespace virtualBatch
