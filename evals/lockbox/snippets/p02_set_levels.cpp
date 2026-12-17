#include <cstdint>
#include <set>
#include <vector>

// Adds or removes a price level per message; returns best level plus level count.
uint64_t run(const std::vector<uint64_t>& input) {
    std::set<uint64_t> levels;
    for (uint64_t v : input) {
        uint64_t px = v & 0xFFF;
        if (v & 0x1000) levels.insert(px);
        else levels.erase(px);
    }
    uint64_t best = levels.empty() ? 0 : *levels.rbegin();
    return best + levels.size();
}
