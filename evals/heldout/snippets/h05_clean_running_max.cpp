#include <cstdint>
#include <vector>

// Returns the sum over all positions of the largest value seen so far (running maximum).
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t best = 0, total = 0;
    for (uint64_t v : input) {
        best = v > best ? v : best;
        total += best;
    }
    return total;
}
