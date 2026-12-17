#include <chrono>
#include <cstdint>
#include <vector>

// Stamps every message with the wall clock and sums the messages.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        auto now = std::chrono::system_clock::now();
        if (now.time_since_epoch().count() == 0) ++total;
        total += v & 0xFFFF;
    }
    return total;
}
