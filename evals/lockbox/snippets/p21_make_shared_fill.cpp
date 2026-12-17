#include <cstdint>
#include <memory>
#include <vector>

struct Fill {
    uint64_t px, qty;
    explicit Fill(uint64_t v) : px(v >> 20), qty(v & 0xFFFFF) {}
};

// Wraps each message in a fill object and mixes its price and quantity.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        auto fill = std::make_shared<Fill>(v);
        total += fill->px ^ fill->qty;
    }
    return total;
}
