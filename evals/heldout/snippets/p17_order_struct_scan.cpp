#include <cstdint>
#include <cstring>
#include <vector>

struct Order {
    uint64_t id;
    uint64_t px;
    uint64_t qty;
    uint64_t ts;
    char sym[32];
};

// Builds order records from the input and sums their quantities.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<Order> orders(input.size());
    for (size_t i = 0; i < input.size(); ++i) {
        orders[i].id = i;
        orders[i].px = input[i] >> 16;
        orders[i].qty = input[i] & 0xFFFF;
        orders[i].ts = i * 10;
        std::memcpy(orders[i].sym, "ESZ6", 5);
    }
    uint64_t total = 0;
    for (const Order& o : orders) total += o.qty;
    return total;
}
