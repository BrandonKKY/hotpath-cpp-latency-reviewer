#include <cstdint>
#include <thread>
#include <vector>

// Two threads each sum their half of the input into their own slot.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t counts[2] = {0, 0};
    auto work = [&](int t, size_t begin, size_t end) {
        for (size_t i = begin; i < end; ++i) counts[t] += input[i] >> 3;
    };
    size_t half = input.size() / 2;
    std::thread a(work, 0, 0, half);
    std::thread b(work, 1, half, input.size());
    a.join();
    b.join();
    return counts[0] + counts[1];
}
