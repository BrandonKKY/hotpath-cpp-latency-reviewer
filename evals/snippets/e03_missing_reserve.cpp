#include <cstdint>
#include <vector>

// Keeps every value whose two low bits aren't both zero (shifted down), then sums every 4th kept value.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<uint64_t> kept;
    for (uint64_t v : input) {
        if ((v & 3) != 0) kept.push_back(v >> 2);
    }
    uint64_t total = 0;
    for (size_t i = 0; i < kept.size(); i += 4) total += kept[i];
    return total;
}
