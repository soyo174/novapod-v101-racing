// Frozen four-step MPC proposal. The original tree scores any added root action.
namespace mpc_release {
using namespace sb;

struct Plan { Y moves[4]; F score = -2; };
using Order = array<Y,4>;

int joint(int index) { return 8 * V5_KEEP7[index / 7] + V5_KEEP7[index % 7]; }

Order roles(const G& state) {
    I pods[4];
    τ(TR, state, 0, pods);
    return {Y(pods[0]), Y(pods[1]), Y(pods[2]), Y(pods[3])};
}

struct Legality {
    Y allowed[2][2][8]{};
    Legality(const G& state, const Order& order) { lg(state, order.data(), allowed); }
    int repair(int side, int action) const {
        int a = action / 8, b = action % 8;
        return 8 * (allowed[side][0][a - (!side && a > 4)] ? a : 1)
                 + (allowed[side][1][b - (!side && b > 4)] ? b : 1);
    }
    int policy(const F* logit, int side) const {
        int result = 9;
        F high = -1.f / 0.f;
        for (int i = 0; i < 49; ++i) {
            int a = joint(i);
            if (repair(side, a) == a && logit[i] > high) high = logit[i], result = a;
        }
        return result;
    }
};

struct Planner {
    uint64_t random_state = 0x90579b527df01653ULL;
    Plan previous{}, seed[2], best[64], replies[4];
    bool warm = false;
    Order order;
    vector<Plan> population;
    unordered_set<uint32_t> seen;
    int legal[49], legal_count, columns;
    D evolution, deadline;

    Planner() { population.reserve(13); seen.reserve(4096); }

    int random(int n) {
        random_state ^= random_state << 13;
        random_state ^= random_state >> 7;
        random_state ^= random_state << 17;
        return random_state % uint64_t(n);
    }

    F leaf(const G& state, F* logits) {
        alignas(64) F input[OD];
        F value;
        xf(state, 0, input);
        NET.forward(input, logits, &value);
        return value;
    }

    __attribute__((noinline)) F rollout(const G& start, const Plan& ours, const Plan& theirs) {
        G game = start;
        F discount = 1;
        for (int t = 0; t < 4; ++t) {
            Order active = t ? roles(game) : order;
            Legality ok(game, active);
            G next;
            if (stp(game, next, active.data(), ok.repair(0, ours.moves[t]), ok.repair(1, theirs.moves[t]))) {
                return next.η == DRAW ? 0 : next.η ? -discount : discount;
            }
            game = next;
            discount *= T.g;
        }
        F value = leaf(game, nullptr);
        dv(game, value);
        return discount * value;
    }

    void seed_moves() {
        G game = CU;
        int a = RC[0][0].a, b = RC[1][0].a;
        for (int t = 0; t < 4; ++t) {
            Order active = t ? roles(game) : order;
            Legality ok(game, active);
            if (t && !game.К) {
                F logits[98];
                leaf(game, logits);
                a = ok.policy(logits, 0);
                b = ok.policy(logits + 49, 1);
            }
            seed[0].moves[t] = a;
            seed[1].moves[t] = b;
            if (!game.К) {
                G next;
                stp(game, next, active.data(), a, b);
                game = next;
            }
        }
    }

    void retain(Plan plan) {
        uint32_t key = 0;
        for (Y a : plan.moves) key = (key << 6) | a;
        if (!seen.insert(key).second) return;
        F sum = 0, worst = 1;
        for (int i = 0; i < 2; ++i) {
            if (ms() >= evolution) return;
            F value = rollout(CU, plan, replies[i]);
            sum += value;
            worst = min(worst, value);
        }
        plan.score = .65f * (sum / 2) + .35f * worst;
        auto& lead = best[plan.moves[0]];
        if (plan.score > lead.score) lead = plan;
        auto at = find_if(population.begin(), population.end(), [&](const Plan& p) { return p.score < plan.score; });
        if (at != population.end() || population.size() < 12) {
            population.insert(at, plan);
            if (population.size() > 12) population.pop_back();
        }
    }

    Plan breed() {
        int parents = (population.size() + 1) / 2;
        Plan p = population[random(parents)];
        if (parents > 1 && !random(4)) {
            const Plan& other = population[random(parents)];
            for (int t = 1 + random(3); t < 4; ++t) p.moves[t] = other.moves[t];
        }
        int t = random(4) ? random(4) : 0;
        if (!t) p.moves[0] = legal[random(legal_count)];
        else {
            int a = V5_KEEP7[random(7)];
            p.moves[t] = random(2) ? (p.moves[t] & 7) + 8*a : (p.moves[t] & 56) + a;
        }
        return p;
    }

    Plan finish() {
        stable_sort(best, best+64, [](const Plan& a, const Plan& b) { return a.score > b.score; });
        Plan chosen = best[0];
        if (best[1].score <= -2) return chosen;
        F high = -2;
        for (int i = 0; i < 4 && best[i].score > -2; ++i) {
            F sum = 0, worst = 1;
            for (int j = 0; j < columns; ++j) {
                if (ms() >= deadline) return chosen;
                F value = rollout(CU, best[i], replies[j]);
                if (H2 >= 0) value = (1.f-W2)*value + W2*rollout(HF[H2].g, best[i], replies[j]);
                sum += value;
                worst = min(worst, value);
            }
            F score = .65f * sum / columns + .35f * worst;
            if (score > high) high = score, chosen = best[i];
        }
        return chosen;
    }

    void propose(N& root, D budget, D cutoff) {
        D now = ms();
        deadline = min(cutoff - 2., now + .16 * budget) - .18;
        D start = ms();
        if (deadline - start < .6 || !root.k[0] || root.k[0] == KM || root.k[1] < 2) return;
        evolution = deadline - min(.42 * (deadline - start), .4 + .025 * 16 * (H2 >= 0 ? 2 : 1));
        copy_n(root.o, 4, order.begin());
        seed_moves();
        Legality ok(root.g, order);
        legal_count = 0;
        for (int i = 0; i < 49; ++i) {
            int a = joint(i);
            if (ok.repair(0,a) == a) legal[legal_count++] = a;
        }
        int indices[KM];
        iota(indices, indices + root.k[1], 0);
        stable_sort(indices, indices + root.k[1], [](int a, int b) { return RC[1][a].N > RC[1][b].N; });
        columns = min(4, int(root.k[1]));
        for (int i = 0; i < columns; ++i) {
            replies[i] = seed[1];
            replies[i].moves[0] = RC[1][indices[i]].a;
        }
        population.clear();
        seen.clear();
        for (auto& plan : best) plan.score = -2;
        if (warm) {
            Plan p = previous;
            p.moves[0] = ok.repair(0, previous.moves[1]);
            p.moves[1] = previous.moves[2];
            p.moves[2] = previous.moves[3];
            retain(p);
        }
        for (int i = 0; i < root.k[0] && ms() < evolution; ++i) {
            if (RC[0][i].a >= 64) continue;
            Plan p = seed[0];
            p.moves[0] = RC[0][i].a;
            retain(p);
        }
        while (!population.empty() && legal_count && ms() < evolution) retain(breed());
        if (population.empty()) return;
        previous = finish();
        warm = true;
        int action = previous.moves[0];
        for (int i = 0; i < root.k[0]; ++i) if (RC[0][i].a == action) return;
        RC[0][root.k[0]++] = {.10f, 0.f, 0, action};
    }
};
}
