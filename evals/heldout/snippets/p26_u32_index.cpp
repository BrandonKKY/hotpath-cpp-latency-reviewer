#include <cstdint>
#include <vector>

// Sums three times every other message.
uint64_t run(const std::vector<uint64_t>& input) {
    const uint32_t n = static_cast<uint32_t>(input.size());
    uint64_t total = 0;
    for (uint32_t i = 0; i < n; i += 2) total += input[i] * 3;
    return total;
}
