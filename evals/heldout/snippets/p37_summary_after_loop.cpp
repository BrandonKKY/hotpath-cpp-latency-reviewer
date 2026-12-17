#include <cstdint>
#include <string>
#include <vector>

// Sums the low 16 bits and adds the length of the total's decimal text.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) total += v & 0xFFFF;
    std::string summary = std::to_string(total);
    return total + summary.size();
}
