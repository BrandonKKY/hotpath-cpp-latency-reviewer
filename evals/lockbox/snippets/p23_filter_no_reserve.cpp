#include <cstdint>
#include <vector>

// Keeps messages whose low two bits aren't both zero and sums the kept ones.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<uint64_t> kept;
    for (uint64_t v : input) {
        if ((v & 3) != 0) kept.push_back(v);
    }
    uint64_t total = 0;
    for (uint64_t k : kept) total += k >> 4;
    return total;
}
