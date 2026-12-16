#include <algorithm>
#include <cstdint>
#include <functional>
#include <vector>

// Returns the sum of the 10 largest values (all of them if there are fewer).
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<uint64_t> values(input.begin(), input.end());
    const size_t k = std::min<size_t>(10, values.size());
    std::nth_element(values.begin(), values.begin() + k, values.end(), std::greater<>());
    uint64_t total = 0;
    for (size_t i = 0; i < k; ++i) total += values[i];
    return total;
}
