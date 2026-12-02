// Compile with -DNOVAPOD_NN_LIB -include <standalone.cpp>.
#include <fstream>
#ifdef DONOR_NATIVE
using namespace ZC;
using ProbeModel = ZD;
#define PROBE_CLOCK Zk
#define PROBE_ENCODE ZI
#define PROBE_FORWARD Zc
#else
using namespace zaC;
using ProbeModel = zaD;
#define PROBE_CLOCK zak
#define PROBE_ENCODE zaI
#define PROBE_FORWARD zac
#endif

int main(int argc, char** argv) {
    if (argc != 4) return 1;
    static ProbeModel model;
    model.init();
    std::ofstream outputs(argv[3], std::ios::binary);
    auto evaluate = [&](const float* inputs) {
        alignas(32) float policy[32], value;
        model.PROBE_FORWARD(inputs, policy, value);
        outputs.write(reinterpret_cast<const char*>(policy), sizeof(policy));
        outputs.write(reinterpret_cast<const char*>(&value), sizeof(value));
    };
    alignas(32) float inputs[208];
    size_t samples = 0;
    if (std::string(argv[1]) == "features") {
        std::ifstream features(argv[2], std::ios::binary);
        while (features.read(reinterpret_cast<char*>(inputs), sizeof(inputs))) {
            evaluate(inputs);
            ++samples;
        }
        if (!features.eof() || features.gcount()) return 2;
    } else if (std::string(argv[1]) == "worlds") {
        std::ofstream features(argv[2], std::ios::binary);
        Track track;
        while (std::cin >> track.n >> track.laps) {
            for (int i = 0; i < track.n; ++i) std::cin >> track.cp[i].x >> track.cp[i].y;
            track.prepare();
            int count;
            std::cin >> count;
            for (int t = 0; t < count; ++t) {
                World world;
                std::cin >> world.tick >> world.PROBE_CLOCK[0] >> world.PROBE_CLOCK[1];
                for (auto& pod : world.pods) {
                    int degrees;
                    std::cin >> pod.p.x >> pod.p.y >> pod.v.x >> pod.v.y >> degrees >> pod.next
                             >> pod.passed >> pod.shield >> pod.boost;
                    pod.angle = degrees < 0 ? bearing(track.cp[pod.next]-pod.p) : wrap(degrees*RAD);
                }
                if (!std::cin) return 3;
                for (int team = 0; team < 2; ++team) {
                    int order[4];
                    PROBE_ENCODE(track, world, team, inputs, order);
                    features.write(reinterpret_cast<const char*>(inputs), sizeof(inputs));
                    evaluate(inputs);
                    ++samples;
                }
            }
        }
        features.close();
        if (!features) return 4;
    } else return 5;
    outputs.close();
    if (!outputs || !samples) return 6;
    std::cout << samples << '\n';
    return 0;
}
