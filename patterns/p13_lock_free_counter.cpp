// Pattern 13: lock-free (atomic) vs mutex. Two threads update a shared fill counter; an atomic
// fetch_add avoids the lock/unlock and the risk of a thread sleeping while holding the lock.
#include "bench.hpp"
#include <atomic>
#include <mutex>
#include <thread>

constexpr int kThreads = 2, kPerThread = 200000;

// Slow: every increment takes and releases a std::mutex.
static uint64_t count_with_mutex() {
    uint64_t counter = 0; std::mutex m;
    auto work = [&] { for (int i = 0; i < kPerThread; ++i) { std::lock_guard<std::mutex> g(m); ++counter; } };
    std::thread t1(work), t2(work); t1.join(); t2.join();
    return counter;
}

// Fast: a single atomic read-modify-write per increment, no lock.
static uint64_t count_with_atomic() {
    std::atomic<uint64_t> counter{0};
    auto work = [&] { for (int i = 0; i < kPerThread; ++i) counter.fetch_add(1, std::memory_order_relaxed); };
    std::thread t1(work), t2(work); t1.join(); t2.join();
    return counter.load();
}

int main() {
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = count_with_mutex(); }, 9);
    double fast = median_ns([&] { r2 = count_with_atomic(); }, 9);
    report("13_lock_free_vs_mutex", slow, fast, r1 == r2 && r1 == uint64_t(kThreads) * kPerThread);
}
