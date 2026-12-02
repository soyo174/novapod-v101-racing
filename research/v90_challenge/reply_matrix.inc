// The world is expressed from the opponent's seat. Keep the predicted enemy
// actions (rows), open more of our legal pair choices (columns), and carry
// forward the corresponding four-pod child trees.
bool responseMatrix(const Track& track, int predicted, int alternative, bool certain,
                    std::chrono::steady_clock::time_point deadline) {
    auto& root = pl[0];
    const int rows = root.k[0], columns = root.k[1], oldEdges = root.kid;
    const int extra = 7;
    if (oldEdges < 0 || !columns || columns + extra > zbG ||
        au + rows + columns + extra > zbT || ku + rows * (columns + extra) > zbv) return false;
    const World& world = ws[0];
    const auto* theirs = zbU(0, 0);
    const auto* ours = zbU(0, 1);
    bool included[8][8]{};
    for (int i = 0; i < columns; ++i) included[ours[i].ix[0]][ours[i].ix[1]] = true;
    struct Proposed { int left, right; float value, key; };
    std::array<Proposed, 64> proposals{};
    int count = 0;
    alignas(32) float probabilities[zbj], features[zbg], logits[zbj];
    float rootValue;
    zaQ(track, world, 0, probabilities, rootValue);
    for (int a = 0; a < 8; ++a) {
        if (!zaL(world, 2, a)) continue;
        for (int b = 0; b < 8; ++b) {
            if (included[a][b] || !zaL(world, 3, b)) continue;
            if (std::chrono::steady_clock::now() >= deadline) return false;
            float combined = 0;
            for (int reply = 0; reply < 2; ++reply) {
                const auto& rival = theirs[reply ? alternative : predicted];
                U8 moves[4] = {rival.ix[0], rival.ix[1], U8(a), U8(b)};
                World next = world;
                if (world.tick) next.zbP(track, moves);
                else {
                    Cmd all[4];
                    for (int i = 0; i < 4; ++i) all[i] = zaK(world, i, moves[i]);
                    next.step(track, all);
                }
                int result = next.winner(track);
                float value;
                if (result >= 0) value = float((result == 1) - (result == 0));
                else {
                    int order[4];
                    zaI(track, next, 1, features, order);
                    net->zac(features, logits, value);
                }
                float weight = certain ? .86f : .72f;
                combined += value * (reply ? 1 - weight : weight);
            }
            float prior = probabilities[2*zbk+a] + probabilities[3*zbk+b];
            proposals[count++] = {a, b, combined, combined + .012f * prior};
        }
    }
    std::sort(proposals.begin(), proposals.begin()+count, [](const auto& a, const auto& b){
        return a.key > b.key;
    });
    int added = std::min(count, extra), width = columns + added;
    if (!added) return false;
    int base = au, nextEdges = ku;
    au += rows + width;
    ku += rows * width;
    if (int(ar.size()) < au) ar.resize(au);
    if (int(kd.size()) < ku) kd.resize(ku);
    std::copy_n(ar.data() + root.a0, rows + columns, ar.data() + base);
    std::fill_n(kd.data() + nextEdges, rows * width, -1);
    for (int row = 0; row < rows; ++row)
        std::copy_n(kd.data() + oldEdges + row * columns, columns, kd.data() + nextEdges + row * width);
    root.a0 = base;
    root.kid = nextEdges;
    root.k[1] = U8(width);
    auto* actions = zbU(0,1);
    int visits = 1;
    for (int i = 0; i < columns; ++i) {
        auto& action = actions[i];
        int child = kd[nextEdges + predicted*width + i];
        float q = action.N ? action.W / action.N : -root.v;
        int retain = std::min(10, action.N);
        if (child > 0) {
            const auto& node = pl[child];
            const auto* below = zbU(child,1);
            int samples = 0;
            float total = 0;
            for (int j = 0; j < node.k[1]; ++j) { samples += below[j].N; total += below[j].W; }
            float conditional = samples ? total / samples : -node.v;
            q = .15f * q + .85f * conditional;
        }
        action.N = retain;
        action.W = q * retain;
        action.P *= .81f;
        visits += retain;
    }
    for (int i = 0; i < added; ++i) {
        const auto& choice = proposals[i];
        auto& action = actions[columns+i];
        action.ix[0] = U8(choice.left);
        action.ix[1] = U8(choice.right);
        action.P = .19f / added;
        action.N = 2;
        action.W = 2 * choice.value;
    }
    root.N = visits + 2 * added;
    return true;
}
