#include <cstdint>
#include <vector>

// Returns the sum of each value times its position (1-based), wrapping on overflow.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (size_t i = 0; i < input.size(); ++i) total += input[i] * (i + 1);
    return total;
}
