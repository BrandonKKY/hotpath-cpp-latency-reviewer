#include <array>
#include <cstdint>
#include <vector>

// Hand-written fix of map_orderbook.cpp: the 512 price levels become indexes of a flat array,
// so there is no tree, no heap allocation per level and no double comparison.
uint64_t run(const std::vector<uint64_t>& input) {
    std::array<uint64_t, 512> size_at{};  // index k = price 100.00 + k * 0.01
    for (uint64_t v : input) {
        size_at[v % 512] += (v >> 9) % 100 + 1;
    }
    uint64_t total = 0;
    int levels = 0;
    for (int k = 511; k >= 0 && levels < 10; --k) {  // best bid = highest price first
        if (size_at[k] != 0) {
            total += size_at[k];
            ++levels;
        }
    }
    return total;
}
