#include <cstdint>
#include <functional>
#include <map>
#include <vector>

// Toy order book: each input value is an order (price level and size packed together).
// Returns the total size resting on the 10 best bid levels after all orders are added.
uint64_t run(const std::vector<uint64_t>& input) {
    std::map<double, int*, std::greater<double>> book;  // price -> heap-allocated size
    for (uint64_t v : input) {
        double price = 100.0 + static_cast<double>(v % 512) * 0.01;
        int size = static_cast<int>((v >> 9) % 100) + 1;
        auto it = book.find(price);
        if (it == book.end()) {
            book[price] = new int(size);
        } else {
            *it->second += size;
        }
    }
    uint64_t total = 0;
    int levels = 0;
    for (auto& [price, size] : book) {
        if (levels++ == 10) break;
        total += static_cast<uint64_t>(*size);
    }
    for (auto& [price, size] : book) delete size;
    return total;
}
