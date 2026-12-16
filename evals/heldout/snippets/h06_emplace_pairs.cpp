#include <cstdint>
#include <utility>
#include <vector>

// Pairs each value with its index, then returns the sum of index * value over the pairs whose value is even.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<std::pair<uint64_t, uint64_t>> pairs;
    for (size_t i = 0; i < input.size(); ++i) pairs.emplace_back(i, input[i]);
    uint64_t total = 0;
    for (const auto& [i, v] : pairs) {
        if (v % 2 == 0) total += i * v;
    }
    return total;
}
