#include <cstdint>
#include <string>
#include <vector>

// Formats each value as "<price>:<qty>" and reads the quantity back; returns the sum of quantities.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        std::string msg = std::to_string(v >> 12) + ":" + std::to_string(v & 0xFFF);
        size_t colon = msg.find(':');
        total += std::stoull(msg.substr(colon + 1));
    }
    return total;
}
