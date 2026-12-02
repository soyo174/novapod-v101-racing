// This adapter runs the decision block extracted from the standalone source.
#include <algorithm>
#include <cstdint>
#include <memory>
#define NOVAPOD_NN_LIB
#include "@INCLUDE@"
@UNDEF@
using namespace @NAMESPACE@;

namespace {
struct Race {
    Track track;
    @SEARCH@ search;
    @OBSERVER@ observer;
};
std::unique_ptr<Race> race;
@NET@ model;
bool initialized = false;
}

extern "C" __declspec(dllexport) int bot_reset(int laps, int count, const int32_t* coordinates) {
    if (count < 2 || count > @CAP@ || laps < 1) return 1;
    race = std::make_unique<Race>();
    auto& track = race->track;
    track.laps = laps;
    track.n = count;
    for (int i = 0; i < count; ++i) {
        track.cp[i].x = coordinates[i * 2];
        track.cp[i].y = coordinates[i * 2 + 1];
    }
    track.prepare();
    if (!initialized) {
        model.init();
        initialized = true;
    }
    return 0;
}

extern "C" __declspec(dllexport) int bot_turn(const int32_t* input, int32_t* result) {
    if (!race) return 1;
    auto& tr = race->track;
    auto& obs = race->observer;
    auto& mc = race->search;
    auto& net = model;
    @OBSERVER@::@RECORD@ @INPUT@[4];
    for (int i = 0; i < 4; ++i) {
        const int32_t* row = input + 6 * i;
        auto& pod = @INPUT@[i];
        pod.x = row[0]; pod.y = row[1]; pod.vx = row[2]; pod.vy = row[3];
        pod.angleDeg = row[4]; pod.next = row[5];
    }
    @BODY@
    for (int i = 0; i < 2; ++i) {
        result[3 * i] = static_cast<int32_t>(@ROUND@(out[i].target.x));
        result[3 * i + 1] = static_cast<int32_t>(@ROUND@(out[i].target.y));
        int power = out[i].power;
        result[3 * i + 2] = power == -1 || power == -2 ? power : std::clamp(power, 0, 200);
    }
    return 0;
}

extern "C" __declspec(dllexport) void bot_end() {
    race.reset();
}
