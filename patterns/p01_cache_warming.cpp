// Pattern 1: cache warming. Touch the data the hot path needs *before* the latency-critical moment,
// so the first real event doesn't pay for cache misses. Only the hot path is timed in both cases.
#include "bench.hpp"

static std::vector<uint64_t> g_table(1 << 17);       // 1 MB "instrument table" the hot path reads (fits in L2/L3)
static std::vector<uint64_t> g_thrash(64 << 20 >> 3); // 64 MB buffer used to evict caches

// Evicts the table from cache by streaming through a large unrelated buffer (simulates idle time).
static void evict_cache() {
    for (auto& x : g_thrash) x += 1;
    do_not_optimize(g_thrash[0]);
}

// Reads every table entry once so it is resident in cache (the "warm-up" step, done off the hot path).
static void warm_cache() {
    uint64_t s = 0;
    for (auto x : g_table) s += x;
    do_not_optimize(s);
}

// The latency-critical work: look up the instrument for each incoming order id.
static uint64_t hot_path(const std::vector<uint64_t>& ids) {
    uint64_t s = 0;
    for (auto id : ids) s += g_table[id & (g_table.size() - 1)];
    return s;
}

int main() {
    for (size_t i = 0; i < g_table.size(); ++i) g_table[i] = i * 2654435761u;
    auto ids = random_input(4000, 0, g_table.size() - 1);  // a short burst of orders right after an idle period
    std::vector<double> cold, warm;
    uint64_t r1 = 0, r2 = 0;
    for (int rep = 0; rep < 31; ++rep) {
        evict_cache();
        auto a = std::chrono::steady_clock::now(); r1 = hot_path(ids); auto b = std::chrono::steady_clock::now();
        cold.push_back(std::chrono::duration<double, std::nano>(b - a).count());
        evict_cache(); warm_cache();
        a = std::chrono::steady_clock::now(); r2 = hot_path(ids); b = std::chrono::steady_clock::now();
        warm.push_back(std::chrono::duration<double, std::nano>(b - a).count());
    }
    std::sort(cold.begin(), cold.end()); std::sort(warm.begin(), warm.end());
    report("01_cache_warming", cold[15], warm[15], r1 == r2);
}
