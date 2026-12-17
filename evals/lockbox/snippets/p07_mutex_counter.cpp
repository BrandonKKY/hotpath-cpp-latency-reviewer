#include <cstdint>
#include <mutex>
#include <thread>
#include <vector>

// Two threads add the low byte of their half of the input to a shared total.
uint64_t run(const std::vector<uint64_t>& input) {
    std::mutex m;
    uint64_t total = 0;
    auto work = [&](size_t begin, size_t end) {
        for (size_t i = begin; i < end; ++i) {
            std::lock_guard<std::mutex> lock(m);
            total += input[i] & 0xFF;
        }
    };
    size_t half = input.size() / 2;
    std::thread a(work, 0, half);
    std::thread b(work, half, input.size());
    a.join();
    b.join();
    return total;
}
