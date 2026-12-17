#include <array>
#include <cstdint>
#include <vector>

// Folds the input into a 1024-slot ring and xors the slots.
uint64_t run(const std::vector<uint64_t>& input) {
    constexpr size_t kRing = 1024;
    std::array<uint64_t, kRing> ring{};
    for (size_t i = 0; i < input.size(); ++i) ring[i % kRing] += input[i];
    uint64_t total = 0;
    for (uint64_t x : ring) total ^= x;
    return total;
}
