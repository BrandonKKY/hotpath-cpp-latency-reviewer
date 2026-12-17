#include <cstdint>
#include <vector>

// Computes a fee per message into a buffer, then sums the buffer.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<uint64_t> fees;
    fees.reserve(input.size());
    for (uint64_t v : input) fees.push_back((v & 0xFFFF) * 3);
    uint64_t total = 0;
    for (uint64_t f : fees) total += f;
    return total;
}
