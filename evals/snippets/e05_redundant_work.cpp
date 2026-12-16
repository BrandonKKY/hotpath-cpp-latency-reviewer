#include <cmath>
#include <cstdint>
#include <vector>

// Scales the low 16 bits of each value by the log of the input size and adds up the integer parts.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        double scale = std::log(static_cast<double>(input.size() + 1));
        total += static_cast<uint64_t>(static_cast<double>(v & 0xFFFF) * scale);
    }
    return total;
}
