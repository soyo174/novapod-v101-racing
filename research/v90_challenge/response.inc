// Included inside the strategy namespace. The search observes only the four
// public pods. Each branch supplies a fresh reply to the resulting position.
using TeamMove = std::array<Cmd, 2>;
using SearchTree = zaF;
using Network = zaD;
using Deadline = std::chrono::steady_clock::time_point;

struct RouteOption {
    TeamMove move;
    double score = 0;
};

static bool sameMove(const TeamMove& first, const TeamMove& second) {
    for (int i = 0; i < 2; ++i) {
        if (first[i].power != second[i].power ||
            (first[i].target - second[i].target).norm2() > 1) return false;
    }
    return true;
}

static void addRoute(std::vector<RouteOption>& options, TeamMove move) {
    for (const auto& option : options)
        if (sameMove(option.move, move)) return;
    options.push_back({move});
}

static std::vector<TeamMove> replies(const SearchTree& tree, int team, int count) {
    const auto& root = tree.pl[0];
    const auto* choices = tree.zbU(0, team);
    std::array<int, zbG> indexes{};
    for (int i = 0; i < root.k[team]; ++i) indexes[i] = i;
    std::sort(indexes.begin(), indexes.begin() + root.k[team], [&](int a, int b) {
        if (choices[a].N != choices[b].N) return choices[a].N > choices[b].N;
        return choices[a].P > choices[b].P;
    });
    std::vector<TeamMove> result;
    for (int i = 0; i < std::min(count, int(root.k[team])); ++i)
        result.push_back(tree.zaU(0, team, indexes[i]));
    return result;
}

static World after(const Track& track, World world, const TeamMove& own, const TeamMove& other) {
    Cmd all[4] = {own[0], own[1], other[0], other[1]};
    world.step(track, all);
    return world;
}

static float policy(const Track& track, const World& world, const Network& network,
                    int team, U8* actions) {
    alignas(32) float inputs[zbg], logits[zbj];
    float value;
    int order[4];
    zaI(track, world, team, inputs, order);
    network.zac(inputs, logits, value);
    if (actions) {
        for (int row = 0; row < 4; ++row) {
            const int pod = order[row];
            float best = -1e30f;
            for (int a = 0; a < zbk; ++a) {
                float logit = logits[row * zbk + a];
                if (logit > best && zaL(world, pod, a)) {
                    best = logit;
                    actions[pod] = U8(a);
                }
            }
        }
    }
    return team ? -value : value;
}

static bool policyRoll(const Track& track, World world, const Network& network, int horizon,
                       int parity, Deadline deadline, double& score) {
    double total = 0, weights = 0;
    for (int step = 0; step <= horizon; ++step) {
        if (std::chrono::steady_clock::now() >= deadline) return false;
        const int winner = world.winner(track);
        if (winner >= 0) {
            score = (winner == 0) - (winner == 1);
            return true;
        }
        U8 actions[4]{};
        const float value = policy(track, world, network, (step + parity) % 2, actions);
        if (step == horizon || step % 4 == 0) {
            double weight = 1.0 + step;
            total += weight * value;
            weights += weight;
        }
        if (step < horizon) world.zbP(track, actions);
    }
    score = total / weights;
    return true;
}

static std::vector<Cmd> proposals(const Track& track, const World& world, int id,
                                  const Cmd& anchor) {
    const Pod& pod = world.pods[id];
    const Vec gate = track.cp[pod.next], outgoing = track.za8[pod.next];
    std::vector<Cmd> list{anchor};
    auto aim = [&](Vec direction, int power) {
        if (direction.norm2() < 1) return;
        double angle = bearing(direction);
        if (world.tick) angle = pod.angle + clampd(wrap(angle - pod.angle), -zbm, zbm);
        Cmd candidate = zae(pod, angle, power);
        for (const Cmd& other : list)
            if (candidate.power == other.power && (candidate.target - other.target).norm2() < 4) return;
        list.push_back(candidate);
    };
    const Vec direct = gate - pod.p;
    const Vec across{-outgoing.y, outgoing.x};
    const Vec exitAim = direct + outgoing * 430.0 - pod.v * 2.8;
    const int drive = pod.shield ? 0 : 200;
    aim(exitAim, drive);
    for (int sign : {-1, 1}) {
        aim(exitAim + across * (sign * 520.0), drive);
        if (pod.boost && !pod.shield) aim(exitAim + across * (sign * 520.0), -2);
        if (world.tick && zaL(world, id, 6)) {
            const double angle = pod.angle + sign * zbm;
            aim({std::cos(angle), std::sin(angle)}, -1);
        }
    }
    for (int target = 2; target < 4; ++target) {
        const Pod& rival = world.pods[target];
        const Vec lead = rival.v * 2.6 + zaj(rival.angle) * (world.tick ? 350.0 : 900.0);
        const Vec intercept = rival.p + lead - pod.p - pod.v * 1.5;
        aim(intercept, drive);
        if (pod.boost && !pod.shield) aim(intercept, -2);
    }
    if (!world.tick) {
        for (int degrees : {-70, -35, 35, 70}) {
            double angle = bearing(direct) + degrees * RAD;
            Vec direction{std::cos(angle), std::sin(angle)};
            aim(direction, drive);
            if (pod.boost) aim(direction, -2);
        }
    }
    return list;
}

static bool routeTurn(const World& world) {
    if (!world.tick) return true;
    if (world.tick % 3) return false;
    if (world.zak[0] < 55) return true;
    for (int i = 0; i < 2; ++i)
        for (int j = 2; j < 4; ++j)
            if ((world.pods[i].p - world.pods[j].p).norm2() < 2100.0 * 2100.0) return true;
    return false;
}

static TeamMove chooseRoute(const Track& track, const World& world, const Network& network,
                            const SearchTree& tree, TeamMove incumbent, Deadline deadline) {
    const auto own = replies(tree, 0, 3);
    const auto enemy = replies(tree, 1, 3);
    if (own.empty() || enemy.empty()) return incumbent;
    std::vector<RouteOption> candidates;
    addRoute(candidates, incumbent);
    for (const auto& move : own) addRoute(candidates, move);
    const auto first = proposals(track, world, 0, incumbent[0]);
    const auto second = proposals(track, world, 1, incumbent[1]);
    for (const auto& a : first) addRoute(candidates, {a, incumbent[1]});
    for (const auto& b : second) addRoute(candidates, {incumbent[0], b});
    if (!world.tick)
        for (const auto& a : first)
            for (const auto& b : second) addRoute(candidates, {a, b});

    for (auto& option : candidates) {
        double sum = 0;
        for (int reply = 0; reply < std::min(2, int(enemy.size())); ++reply) {
            if (std::chrono::steady_clock::now() >= deadline) return incumbent;
            World next = after(track, world, option.move, enemy[reply]);
            sum += policy(track, next, network, reply, nullptr) * (reply ? 0.3 : 0.7);
        }
        option.score = sum;
    }
    // Always keep the searched policy as a paired control at each horizon.
    std::stable_sort(candidates.begin() + 1, candidates.end(),
                     [](const auto& a, const auto& b) { return a.score > b.score; });
    candidates.resize(std::min(candidates.size(), size_t(world.tick ? 7 : 18)));
    TeamMove selected = incumbent;
    for (int horizon : {6, 20, 64, 500}) {
        for (auto& option : candidates) {
            double mean = 0, worst = 2;
            int n = std::min(int(enemy.size()), horizon == 6 ? 2 : 3);
            for (int reply = 0; reply < n; ++reply) {
                double value;
                if (!policyRoll(track, after(track, world, option.move, enemy[reply]), network,
                                horizon, reply % 2, deadline, value)) return selected;
                mean += value * (reply ? 1 : 3);
                worst = std::min(worst, value);
            }
            option.score = 0.8 * mean / (n + 2) + 0.2 * worst;
        }
        std::stable_sort(candidates.begin() + 1, candidates.end(),
                         [](const auto& a, const auto& b) { return a.score > b.score; });
        if (candidates.size() > 1 && candidates[1].score > candidates[0].score + 0.035)
            selected = candidates[1].move;
        else selected = incumbent;
        candidates.resize(std::min(candidates.size(), size_t(horizon == 6 ? 6 : 3)));
    }
    return selected;
}
