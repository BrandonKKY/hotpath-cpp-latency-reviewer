#include <bit>
#include <cstdint>
#include <vector>

// Spreads values over a table sized to the next power of two above the input size; returns the fullest slot's count.
uint64_t run(const std::vector<uint64_t>& input) {
    const uint64_t buckets = std::bit_ceil(input.size() + 1);
    std::vector<uint32_t> count(buckets, 0);
    for (uint64_t v : input) ++count[v % buckets];
    uint64_t best = 0;
    for (uint32_t c : count) best = c > best ? c : best;
    return best;
}
