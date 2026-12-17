#include <cstdint>
#include <vector>

// Returns the sum of 7 * v + 1 over the input.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) total += v * 7 + 1;
    return total;
}
