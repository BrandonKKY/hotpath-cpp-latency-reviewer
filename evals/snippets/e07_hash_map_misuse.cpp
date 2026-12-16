#include <cstdint>
#include <unordered_map>
#include <vector>

// Counts orders per symbol id (low 12 bits) and returns the sum of id * count.
uint64_t run(const std::vector<uint64_t>& input) {
    std::unordered_map<uint64_t, uint64_t> counts;
    for (uint64_t v : input) {
        uint64_t id = v & 0xFFF;
        if (counts.find(id) != counts.end()) {
            counts[id] += 1;
        } else {
            counts[id] = 1;
        }
    }
    uint64_t total = 0;
    for (const auto& [id, c] : counts) total += id * c;
    return total;
}
