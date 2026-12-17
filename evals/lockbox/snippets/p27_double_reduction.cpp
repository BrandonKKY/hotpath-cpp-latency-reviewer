#include <cstdint>
#include <vector>

// Sums the low 24 bits of every message as a scaled double.
uint64_t run(const std::vector<uint64_t>& input) {
    double acc = 0.0;
    for (uint64_t v : input) acc += static_cast<double>(v & 0xFFFFFF) * 1e-3;
    return static_cast<uint64_t>(acc);
}
