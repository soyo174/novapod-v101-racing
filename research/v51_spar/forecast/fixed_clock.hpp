// Test-only clock for packed versus human-readable source command parity.
#include <chrono>
namespace std::chrono {
struct ForecastTestClock {
    static steady_clock::time_point now() {
        static long long tick;
        return steady_clock::time_point(steady_clock::duration(++tick * 250000));
    }
};
}
#define steady_clock ForecastTestClock
