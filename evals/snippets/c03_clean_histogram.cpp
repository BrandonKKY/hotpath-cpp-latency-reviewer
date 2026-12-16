#include <array>
#include <cstdint>
#include <vector>

// Counts values by their top byte (inputs are 32-bit) in a fixed table and returns the sum of count squared.
uint64_t run(const std::vector<uint64_t>& input) {
    std::array<uint64_t, 256> count{};
    for (uint64_t v : input) ++count[(v >> 24) & 0xFF];
    uint64_t total = 0;
    for (uint64_t c : count) total += c * c;
    return total;
}
