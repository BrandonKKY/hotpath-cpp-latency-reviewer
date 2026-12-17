#include <cstdint>
#include <vector>

static uint64_t score(uint64_t v) {
    uint64_t h = v;
    for (int r = 0; r < 32; ++r) h = (h ^ (h >> 7)) * 0x9E3779B97F4A7C15ull;
    return h >> 58;
}

// Sums messages that are multiples of 8 and pass a scoring check.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        if ((v & 7) == 0 && score(v) > 16) total += v;
    }
    return total;
}
