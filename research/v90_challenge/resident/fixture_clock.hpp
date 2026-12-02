// Only included in the separate equivalence-test binaries.
#include <bits/stdc++.h>
#include <immintrin.h>
namespace std::chrono {
struct FixtureClock {
    using time_point = steady_clock::time_point;
    static time_point now() {
        static int64_t ticks = 0;
        return time_point(microseconds(++ticks * 800));
    }
};
}
#define steady_clock FixtureClock
