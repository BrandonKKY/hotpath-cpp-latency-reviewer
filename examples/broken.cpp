#include <cstdint>
#include <vector>

// Demo of broken input: the page must show the g++ error, not crash.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (uint64_t v : input) total += v
    return totl;
}
