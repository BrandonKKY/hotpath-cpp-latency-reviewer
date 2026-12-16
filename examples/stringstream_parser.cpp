#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

// Tick parser: formats each input value as a "price,qty" text message, then parses it back.
// Returns the sum of price * qty over all ticks (price in cents).
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        std::string msg = std::to_string(v % 100000) + "," + std::to_string(v % 1000);
        std::stringstream ss(msg);
        std::string price_text, qty_text;
        std::getline(ss, price_text, ',');
        std::getline(ss, qty_text, ',');
        uint64_t price = static_cast<uint64_t>(std::stod(price_text));
        uint64_t qty = static_cast<uint64_t>(std::stoi(qty_text));
        total += price * qty;
    }
    return total;
}
