#include <cstdint>
#include <vector>

struct Order {
    uint64_t id, price, qty, timestamp, trader, venue, flags, reserved;
};

// Stores every order with all its fields, then reports the weighted quantity per venue (5 venues).
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<Order> orders(input.size());
    for (size_t i = 0; i < input.size(); ++i) {
        orders[i] = Order{i, input[i] & 0xFFFF, input[i] >> 16, i * 7, i % 13, input[i] % 5, 0, 0};
    }
    uint64_t total = 0;
    for (uint64_t venue = 0; venue < 5; ++venue) {
        for (const Order& o : orders) {
            if (o.venue == venue) total += o.qty * (venue + 1);
        }
    }
    return total;
}
