#include <cstdint>
#include <mutex>
#include <queue>
#include <thread>
#include <vector>

// A producer hands every message to a consumer thread, which sums them.
uint64_t run(const std::vector<uint64_t>& input) {
    std::queue<uint64_t> q;
    std::mutex m;
    uint64_t total = 0;
    std::thread consumer([&] {
        size_t got = 0;
        while (got < input.size()) {
            std::lock_guard<std::mutex> lock(m);
            if (!q.empty()) {
                total += q.front();
                q.pop();
                ++got;
            }
        }
    });
    for (uint64_t v : input) {
        std::lock_guard<std::mutex> guard(m);
        q.push(v);
    }
    consumer.join();
    return total;
}
