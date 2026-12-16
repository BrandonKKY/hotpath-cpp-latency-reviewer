#include <cstdint>
#include <string>
#include <vector>

// Builds a text key for each order ("id-<n>") and adds up the key lengths and the key's last digit.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) {
        std::string key = "id-" + std::to_string(v % 1000000);
        total += key.size() + static_cast<uint64_t>(key.back() - '0');
    }
    return total;
}
