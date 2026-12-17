#include <cstdint>
#include <vector>

static uint64_t sum_window(std::vector<uint64_t> w) {
    uint64_t s = 0;
    for (uint64_t x : w) s += x;
    return s;
}

// Sums the input in windows of 8.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (size_t i = 0; i + 8 <= input.size(); i += 8) {
        std::vector<uint64_t> window(input.begin() + i, input.begin() + i + 8);
        total += sum_window(window);
    }
    return total;
}
