#include <cstdint>
#include <vector>

// Sums price times quantity for messages that pass three checks.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        uint64_t px = v & 0xFFFF, qty = (v >> 16) & 0xFF, side = (v >> 24) & 3;
        if (px == 0) continue;
        if (qty < 8) continue;
        if (side == 3) continue;
        total += px * qty;
    }
    return total;
}
