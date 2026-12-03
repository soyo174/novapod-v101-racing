// Local workload calibration. The submitted bot uses the platform's steady clock.
#include <bits/stdc++.h>
#include <immintrin.h>

#ifndef ARENA_CLOCK_PERMILLE
#error Set ARENA_CLOCK_PERMILLE to the calibrated local/server throughput ratio times 1000
#endif

namespace std::chrono {
struct ArenaClock {
    using time_point = steady_clock::time_point;
    static time_point now() {
        static const auto start = steady_clock::now();
        const auto elapsed = steady_clock::now() - start;
        return start + steady_clock::duration(elapsed.count() * ARENA_CLOCK_PERMILLE / 1000);
    }
};
}
#define steady_clock ArenaClock
