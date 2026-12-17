#include <cstdint>
#include <vector>

// Counts the decimal digits of every message.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        std::vector<uint64_t> digits;
        for (uint64_t x = v; x != 0; x /= 10) digits.push_back(x % 10);
        total += digits.size();
    }
    return total;
}
