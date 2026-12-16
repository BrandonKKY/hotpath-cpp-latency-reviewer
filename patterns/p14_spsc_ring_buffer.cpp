// Pattern 14: Disruptor-style SPSC ring buffer vs mutex-protected std::queue. A pre-allocated,
// power-of-two ring with one producer and one consumer needs only two atomic sequence numbers:
// no locks, no allocation per message, and head/tail on separate cache lines (no false sharing).
#include "bench.hpp"
#include <atomic>
#include <mutex>
#include <queue>
#include <thread>

constexpr uint64_t kMessages = 1000000;

// Slow: classic producer/consumer with a mutex around std::queue (allocates as it grows).
static uint64_t pass_with_mutex_queue() {
    std::queue<uint64_t> q; std::mutex m; uint64_t sum = 0;
    std::thread consumer([&] {
        uint64_t got = 0;
        while (got < kMessages) {
            std::lock_guard<std::mutex> g(m);
            while (!q.empty()) { sum += q.front(); q.pop(); ++got; }
        }
    });
    for (uint64_t i = 1; i <= kMessages; ++i) { std::lock_guard<std::mutex> g(m); q.push(i); }
    consumer.join();
    return sum;
}

// Lock-free single-producer single-consumer ring buffer with fixed capacity.
template <class T, size_t N>
class SpscRing {
    static_assert((N & (N - 1)) == 0, "capacity must be a power of two");
    alignas(64) std::atomic<size_t> head_{0};  // written by consumer
    alignas(64) std::atomic<size_t> tail_{0};  // written by producer
    alignas(64) T buf_[N];
public:
    // Producer: returns false if the ring is full.
    bool push(const T& v) {
        size_t t = tail_.load(std::memory_order_relaxed);
        if (t - head_.load(std::memory_order_acquire) == N) return false;
        buf_[t & (N - 1)] = v;
        tail_.store(t + 1, std::memory_order_release);
        return true;
    }
    // Consumer: returns false if the ring is empty.
    bool pop(T& out) {
        size_t h = head_.load(std::memory_order_relaxed);
        if (h == tail_.load(std::memory_order_acquire)) return false;
        out = buf_[h & (N - 1)];
        head_.store(h + 1, std::memory_order_release);
        return true;
    }
};

// Fast: same message flow through the lock-free ring.
static uint64_t pass_with_ring() {
    static SpscRing<uint64_t, 4096> ring;
    uint64_t sum = 0;
    std::thread consumer([&] { uint64_t v, got = 0; while (got < kMessages) if (ring.pop(v)) { sum += v; ++got; } });
    for (uint64_t i = 1; i <= kMessages; ++i) while (!ring.push(i)) {}
    consumer.join();
    return sum;
}

int main() {
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = pass_with_mutex_queue(); }, 5);
    double fast = median_ns([&] { r2 = pass_with_ring(); }, 5);
    report("14_spsc_ring_vs_mutex_queue", slow, fast, r1 == r2 && r1 == kMessages * (kMessages + 1) / 2);
}
