#include <cstdint>
#include <unordered_map>
#include <vector>

// Counts messages per symbol id; returns distinct ids plus the largest count.
uint64_t run(const std::vector<uint64_t>& input) {
    std::unordered_map<uint64_t, uint64_t> counts;
    for (uint64_t v : input) {
        uint64_t k = v & 0x3FF;
        if (counts.count(k)) counts[k] += 1;
        else counts[k] = 1;
    }
    uint64_t most = 0;
    for (const auto& kv : counts) most = kv.second > most ? kv.second : most;
    return counts.size() + most;
}
