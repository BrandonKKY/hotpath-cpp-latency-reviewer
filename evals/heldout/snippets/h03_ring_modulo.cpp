#include <cstdint>
#include <vector>

// Moving sum over a ring buffer whose capacity comes from the input size; returns the sum of all window totals.
uint64_t run(const std::vector<uint64_t>& input) {
    const size_t capacity = input.size() / 8 + 1;
    std::vector<uint64_t> ring(capacity, 0);
    uint64_t window = 0, total = 0;
    for (size_t i = 0; i < input.size(); ++i) {
        uint64_t& slot = ring[i % capacity];
        window += input[i] - slot;
        slot = input[i];
        total += window;
    }
    return total;
}
