#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>

namespace racecal {
using Counts = std::array<std::int64_t, 9>;
enum Event { evaluation, expansion, visit, level, choice, simulation, collision, copy, startup };
constexpr Counts price = {CALIBRATION_PRICES};
inline Counts events{}, at_prediction{};
inline bool replay = std::getenv("RACE_WORK_REPLAY") != nullptr;
inline bool collect = std::getenv("RACE_WORK_COLLECT") != nullptr;
inline int rate = [] {
    const char* text = std::getenv("RACE_WORK_RATE_PERMILLE");
    if (!text) return 1000;
    char* end;
    auto parsed = std::strtol(text, &end, 10);
    if (*end || parsed < 100 || parsed > 10000) std::abort();
    return static_cast<int>(parsed);
}();
inline int prediction_quota, total_quota, turn = -1;

inline void begin() {
    ++turn;
    events = {};
    at_prediction = {};
    prediction_quota = total_quota = -1;
}

inline std::int64_t elapsed_ns() {
    std::int64_t ns = 0;
    for (unsigned i = 0; i < events.size(); ++i) ns += events[i] * price[i];
    return ns * 1000 / rate;
}

struct Clock {
    using time_point = std::chrono::steady_clock::time_point;
    static time_point now() {
        return time_point(std::chrono::duration_cast<time_point::duration>(
            std::chrono::nanoseconds(elapsed_ns())));
    }
};

inline bool searching(bool prediction, bool before_deadline) {
    if (!collect) return before_deadline;
    if (prediction && prediction_quota < 0) return before_deadline && events[visit] < total_quota;
    return events[visit] < (prediction ? prediction_quota : total_quota);
}

inline void split() { at_prediction = events; }

inline void report() {
    if (!replay) return;
    std::fprintf(stderr, "work %d %lld", turn, static_cast<long long>(elapsed_ns()));
    for (const auto& counts : {at_prediction, events})
        for (auto v : counts) std::fprintf(stderr, " %lld", static_cast<long long>(v));
}
}
