#include <cstdint>
#include <vector>

__attribute__((noinline)) static uint64_t fee_bps(uint64_t qty) { return qty * 3 / 10000; }

// Sums the fee on every message's quantity.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) total += fee_bps(v & 0xFFFFF);
    return total;
}
