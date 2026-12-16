#include <cstdint>
#include <list>
#include <vector>

// Keeps a FIFO of resting order sizes: odd values add an order, even values fill the oldest; returns the filled total.
uint64_t run(const std::vector<uint64_t>& input) {
    std::list<uint64_t> pending;
    uint64_t filled = 0;
    for (uint64_t v : input) {
        if (v & 1) {
            pending.push_back(v >> 8);
        } else if (!pending.empty()) {
            filled += pending.front();
            pending.pop_front();
        }
    }
    return filled + pending.size();
}
