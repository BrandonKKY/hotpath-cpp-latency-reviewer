#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

// Aggregates size per symbol|bucket key; returns keys plus the total.
uint64_t run(const std::vector<uint64_t>& input) {
    const std::string kSym = "ESZ6";
    std::unordered_map<std::string, uint64_t> book;
    for (uint64_t v : input) {
        std::string key = kSym + "|" + std::to_string(v & 15);
        book[key] += v >> 8;
    }
    uint64_t total = book.size();
    for (const auto& kv : book) total += kv.second;
    return total;
}
