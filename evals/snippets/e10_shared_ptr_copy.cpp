#include <cstdint>
#include <memory>
#include <vector>

struct Order {
    uint64_t price;
    uint64_t qty;
};

// Price times quantity of one order.
static uint64_t notional(std::shared_ptr<Order> o) { return o->price * o->qty; }

// Builds the orders once, then adds up their notional 8 times (one pass per risk check).
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<std::shared_ptr<Order>> orders;
    orders.reserve(input.size());
    for (uint64_t v : input) orders.push_back(std::make_shared<Order>(Order{v & 0xFFFF, (v >> 16) & 0xFF}));
    uint64_t total = 0;
    for (int pass = 0; pass < 8; ++pass) {
        for (auto o : orders) total += notional(o);
    }
    return total;
}
