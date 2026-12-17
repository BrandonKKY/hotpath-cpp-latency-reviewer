#include <cstdint>
#include <stdexcept>
#include <vector>

static uint64_t checked_qty(uint64_t v) {
    if ((v & 0x3) == 0) throw std::invalid_argument("zero lot");
    return v & 0xFFFF;
}

// Sums quantities, counting messages whose lot check fails.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0, rejected = 0;
    for (uint64_t v : input) {
        try {
            total += checked_qty(v);
        } catch (const std::invalid_argument&) {
            ++rejected;
        }
    }
    return total + rejected;
}
