#include <algorithm>
#include <cstdint>
#include <vector>

// Sorts the price levels once and counts which of 64 round prices exist.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<uint64_t> levels(input.size());
    for (size_t i = 0; i < input.size(); ++i) levels[i] = input[i] & 0xFFFF;
    std::sort(levels.begin(), levels.end());
    uint64_t hits = 0;
    for (uint64_t q = 0; q < 64; ++q) hits += std::binary_search(levels.begin(), levels.end(), q * 1000);
    return hits + (levels.empty() ? 0 : levels.back());
}
