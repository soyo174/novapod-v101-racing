// Training hooks for V110's fixed-work search. Each loaded module owns its rows.
namespace route1 {
constexpr int slot = 0;
std::vector<std::array<float, 325>> roots;
std::vector<std::array<float, 226>> anchors;
uint32_t rng;
int regular, opening, turn;
unsigned anchorDepths;
float noise;

void init() {
    const char* seed = getenv("MPR_ROUTE1_SEED");
    const char* tier = getenv("MPR_ROUTE1_DEEP");
    rng = (seed ? uint32_t(strtoul(seed, nullptr, 10)) : 1u) ^ (0x9e3779b9u * (slot + 1));
    if (!rng) rng = 1;
    const bool deep = tier && *tier == '1';
    regular = deep ? 4800 : 1400;
    opening = deep ? 28000 : 16000;
    noise = deep ? .06f : .10f;
    roots.reserve(500);
    anchors.reserve(300);
}

void startTurn(int n) {
    turn = n;
    anchorDepths = 0;
}

void explore(N& root) {
    if (turn > 6 || root.k[0] < 2) return;
    float sample[49], mass = 0.f;
    for (int i = 0; i < root.k[0]; ++i) {
        rng ^= rng << 13;
        rng ^= rng >> 17;
        rng ^= rng << 5;
        const float u = ((rng & 0x7fffffu) + 1.f) / 8388609.f;
        sample[i] = -logf(u);
        mass += sample[i];
    }
    for (int i = 0; i < root.k[0]; ++i) {
        A& arm = root.c[0][i];
        arm.P = (1.f - noise) * arm.P + noise * sample[i] / mass;
    }
}

void anchor(const float* features, int depth, float value) {
    if (turn % 8 != 3 || depth < 1 || depth > 4 || fabsf(value) < .72f) return;
    const unsigned bit = 1u << depth;
    if (anchorDepths & bit) return;
    anchorDepths |= bit;
    auto& row = anchors.emplace_back();
    copy_n(features, 224, row.data());
    row[224] = value;
    row[225] = float(depth);
}

void record(const N& root) {
    constexpr int fromLattice[8] = {0, 1, 2, 3, -1, 4, 5, 6};
    if (root.n < 32 || root.k[0] < 1 || root.k[1] < 1) return;
    std::array<float, 325> row{};
    int order[4];
    卻(root.g, 0, row.data(), order);
    for (int i = 0; i < 4; ++i) if (order[i] != root.o[i]) abort();
    Y mask[2][2][8];
    勖(root.g, root.o, mask);
    double valueSum = 0;
    int visits = 0;
    for (int side = 0; side < 2; ++side) {
        float* policy = row.data() + 224 + 49 * side;
        for (int a = 0; a < 7; ++a) for (int b = 0; b < 7; ++b) {
            const int ma = side == 0 ? a : 凟[a];
            const int mb = side == 0 ? b : 凟[b];
            policy[7 * a + b] = mask[side][0][ma] && mask[side][1][mb] ? 0.f : -1.f;
        }
        int mass = 0;
        for (int i = 0; i < root.k[side]; ++i) {
            const A& arm = root.c[side][i];
            if (arm.a >= 64) return;
            const int a = fromLattice[arm.a >> 3];
            const int b = fromLattice[arm.a & 7];
            if (a < 0 || b < 0 || policy[7 * a + b] < 0.f) abort();
            policy[7 * a + b] += float(arm.N);
            mass += arm.N;
            if (side == 0) {
                visits += arm.N;
                valueSum += arm.W;
            }
        }
        if (mass < 16) return;
        for (int i = 0; i < 49; ++i) if (policy[i] >= 0.f) policy[i] /= float(mass);
    }
    row[322] = float(std::clamp(valueSum / visits, -1., 1.));
    row[323] = 0.f; // Filled from the completed referee result.
    row[324] = turn == 1 ? .5f : 1.f;
    roots.push_back(row);
}

void finish() {
    const char* directory = getenv("MPR_ROUTE1_DUMP");
    if (!directory) return;
    auto write = [&](const char* label, const auto& rows) {
        const std::string path = std::string(directory) + '/' + label + char('0' + slot) + ".bin";
        FILE* file = fopen(path.c_str(), "wb");
        if (!file) abort();
        if (fwrite(rows.data(), sizeof(rows[0]), rows.size(), file) != rows.size()) abort();
        if (fclose(file) != 0) abort();
    };
    write("root", roots);
    write("anchor", anchors);
}
}
