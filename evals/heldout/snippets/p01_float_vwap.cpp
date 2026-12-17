#include <cstdint>
#include <vector>

// Sums scaled prices in float and returns the integer part.
uint64_t run(const std::vector<uint64_t>& input) {
    float sum = 0.0f;
    for (uint64_t v : input) {
        float px = static_cast<float>(v & 0xFFFF);
        sum += px * 0.01;
    }
    return static_cast<uint64_t>(sum);
}
