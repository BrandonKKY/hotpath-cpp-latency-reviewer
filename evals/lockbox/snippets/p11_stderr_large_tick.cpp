#include <cstdint>
#include <cstdio>
#include <vector>

// Logs ticks whose low 12 bits are zero and sums the low 12 bits.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        if ((v & 0xFFF) == 0) std::fprintf(stderr, "large tick: %llu\n", static_cast<unsigned long long>(v));
        total += v & 0xFFF;
    }
    return total;
}
