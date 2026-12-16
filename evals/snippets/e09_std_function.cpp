#include <cstdint>
#include <functional>
#include <vector>

// Applies one of four price adjustments to each value, picked by its top two bits; returns the sum.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<std::function<uint64_t(uint64_t)>> rules = {
        [](uint64_t x) { return x + 1; },
        [](uint64_t x) { return x * 3; },
        [](uint64_t x) { return x >> 1; },
        [](uint64_t x) { return x ^ 0x5555; },
    };
    uint64_t total = 0;
    for (uint64_t v : input) total += rules[(v >> 30) & 3](v & 0xFFFF);
    return total;
}
