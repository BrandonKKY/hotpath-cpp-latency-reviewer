#include <cstdint>
#include <vector>

// Converts every quantity to lots using a lot size taken from the first message.
uint64_t run(const std::vector<uint64_t>& input) {
    const uint64_t lot = (input.empty() ? 1 : input[0] % 97) + 1;
    uint64_t total = 0;
    for (uint64_t v : input) total += v / lot;
    return total;
}
