#include <cstdint>
#include <stdexcept>
#include <vector>

// Returns the order size (low 6 bits); a size of zero is rejected.
static uint64_t checked_size(uint64_t v) {
    uint64_t size = v & 63;
    if (size == 0) throw std::invalid_argument("zero size");
    return size;
}

// Adds up the sizes of all accepted orders and counts the rejected ones in the top bits.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        try {
            total += checked_size(v);
        } catch (const std::invalid_argument&) {
            total += 1ULL << 40;
        }
    }
    return total;
}
