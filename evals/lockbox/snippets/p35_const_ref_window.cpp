#include <cstdint>
#include <vector>

static uint64_t sum_range(const std::vector<uint64_t>& w, size_t begin, size_t end) {
    uint64_t s = 0;
    for (size_t i = begin; i < end; ++i) s += w[i];
    return s;
}

// Sums the input in windows of 8 through a helper.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (size_t i = 0; i + 8 <= input.size(); i += 8) total += sum_range(input, i, i + 8);
    return total;
}
