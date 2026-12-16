#include <cstdint>
#include <vector>

// Weighted sum of one 512-value window of prices, weights 1..512.
static uint64_t score(std::vector<uint64_t> prices, size_t start) {
    uint64_t s = 0;
    for (size_t i = start; i < start + 512 && i < prices.size(); ++i) s += prices[i] * (i - start + 1);
    return s;
}

// Splits the input into 512-value windows and adds up each window's score.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0;
    for (size_t start = 0; start < input.size(); start += 512) total += score(input, start);
    return total;
}
