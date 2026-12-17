#include <cstdint>
#include <vector>

// Scales the low 16 bits of every message by a bias computed once from the input size.
uint64_t run(const std::vector<uint64_t>& input) {
    const size_t n = input.size();
    const uint64_t bias = n * 3 + 1;
    uint64_t total = 0;
    for (size_t i = 0; i < n; ++i) total += (input[i] & 0xFFFF) * bias;
    return total;
}
