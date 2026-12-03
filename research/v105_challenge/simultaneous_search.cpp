// Policy-guided simultaneous lookahead. Each depth is evaluated from the same
// current observation, and only a fully compared root layer can change the output.
struct Lookahead {
    double deadline;
    int work = 0;
    bool stopped = false;

    float state(const G& game, int depth) {
        if ((++work & 15) == 0 && 勤() >= deadline) stopped = true;
        if (stopped) return 0;
        if (game.劝) return float((game.卷 == 0) - (game.卷 == 1));
        if (depth == 0) {
            alignas(64) F features[剁], score;
            卻(game, 0, features);
            NET.劻(features, nullptr, &score);
            return score;
        }
        N node{};
        node.g = game;
        劲(node, 2);
        float best = -2;
        for (int i = 0; i < min(3, int(node.k[0])) && !stopped; ++i)
            best = max(best, action(node, i, depth, 2));
        return best;
    }

    float action(const N& node, int ours, int depth, int replies) {
        float worst = 2, average = 0, mass = 0;
        for (int j = 0; j < min(replies, int(node.k[1])); ++j) {
            G next;
            匯(node.g, next, node.o, node.c[0][ours].a, node.c[1][j].a);
            float value = state(next, depth - 1);
            if (stopped) return 0;
            float probability = node.c[1][j].P;
            worst = min(worst, value);
            average += probability * value;
            mass += probability;
        }
        return .5f * (worst + (mass > 0 ? average / mass : worst));
    }
};

void decide(int turn, M ours[2], M opponent[2]) {
    N& root = *剈;
    root = {};
    root.g = 分;
    root.勌 = -1;
    劲(root, 0);
    double configured = turn == 1 ? EB1 : 刓;
    double limit = configured > 0 ? configured : (turn == 1 ? 520. : 53.);
    樁(limit * .35, limit);
    int order[刯], count = root.k[0], chosen = 0;
    for (int i = 0; i < count; ++i) order[i] = i;
    Lookahead search{limit};
    for (int depth = 1; depth <= 8; ++depth) {
        float values[刯]{};
        for (int k = 0; k < count; ++k) {
            values[order[k]] = search.action(root, order[k], depth, 3);
            if (search.stopped) break;
        }
        if (search.stopped) break;
        stable_sort(order, order + count, [&](int a, int b) {return values[a] > values[b];});
        chosen = order[0];
        count = min(count, 6);
    }
    儛 = root.c[0][chosen].a >= 64;
    劓(分, root.o, 0, root.c[0][chosen].a, ours);
    劓(分, root.o, 1, root.c[1][0].a, opponent);
}
