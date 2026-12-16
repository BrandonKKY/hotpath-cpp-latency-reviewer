#include <algorithm>
#include <cstdint>
#include <vector>

// Splits each value into its 8 low hex digits, sorts them and adds up largest minus smallest.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        std::vector<uint64_t> digits;
        for (int i = 0; i < 8; ++i) digits.push_back((v >> (4 * i)) & 0xF);
        std::sort(digits.begin(), digits.end());
        total += digits.back() - digits.front();
    }
    return total;
}
