#include <cstdint>
#include <functional>
#include <vector>

// Runs every message through a stored handler and sums the results.
uint64_t run(const std::vector<uint64_t>& input) {
    std::function<uint64_t(uint64_t)> handler = [](uint64_t v) { return (v >> 3) ^ (v << 1); };
    uint64_t total = 0;
    for (uint64_t v : input) total += handler(v);
    return total;
}
