#include <atomic>
#include <cstdint>
#include <thread>
#include <vector>

// Two threads sum their half of the input locally, then add it to the total once.
uint64_t run(const std::vector<uint64_t>& input) {
    std::atomic<uint64_t> total{0};
    auto work = [&](size_t begin, size_t end) {
        uint64_t local = 0;
        for (size_t i = begin; i < end; ++i) local += input[i] >> 3;
        total.fetch_add(local, std::memory_order_relaxed);
    };
    size_t half = input.size() / 2;
    std::thread a(work, 0, half);
    std::thread b(work, half, input.size());
    a.join();
    b.join();
    return total.load();
}
