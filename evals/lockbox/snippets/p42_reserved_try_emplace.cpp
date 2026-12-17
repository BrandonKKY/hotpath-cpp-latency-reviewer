#include <cstdint>
#include <unordered_map>
#include <vector>

// Counts messages per bucket with one lookup each; returns buckets plus the largest count.
uint64_t run(const std::vector<uint64_t>& input) {
    std::unordered_map<uint64_t, uint64_t> counts;
    counts.reserve(256);
    for (uint64_t v : input) {
        auto [it, inserted] = counts.try_emplace(v & 0xFF, 0);
        ++it->second;
    }
    uint64_t most = 0;
    for (const auto& kv : counts) most = kv.second > most ? kv.second : most;
    return counts.size() + most;
}
