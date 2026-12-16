// Pattern 9: prefetching. When you know which memory you will need a few steps ahead
// (e.g. order ids queued for lookup), ask the CPU to start loading it early.
#include "bench.hpp"

// Per-order work done on each looked-up entry (a small hash), so the CPU is busy while memory loads.
static inline uint64_t score(uint64_t v) {
    for (int k = 0; k < 8; ++k) v = (v ^ (v >> 29)) * 0xBF58476D1CE4E5B9ULL;
    return v;
}

// Slow: random lookups into a large table, each one a likely cache miss.
__attribute__((noinline)) static uint64_t lookup_plain(const std::vector<uint64_t>& table, const std::vector<uint64_t>& idx) {
    uint64_t s = 0;
    for (size_t i = 0; i < idx.size(); ++i) s += score(table[idx[i]]);
    return s;
}

// Fast: issue a prefetch for the entry needed 16 iterations later while processing this one.
__attribute__((noinline)) static uint64_t lookup_prefetch(const std::vector<uint64_t>& table, const std::vector<uint64_t>& idx) {
    uint64_t s = 0;
    const size_t n = idx.size(), dist = 16;
    for (size_t i = 0; i < n; ++i) {
        if (i + dist < n) __builtin_prefetch(&table[idx[i + dist]], 0, 0);
        s += score(table[idx[i]]);
    }
    return s;
}

int main() {
    std::vector<uint64_t> table(1 << 24);  // 128 MB, far bigger than cache
    for (size_t i = 0; i < table.size(); ++i) table[i] = i ^ 0x9E3779B97F4A7C15ULL;
    auto idx = random_input(1 << 21, 0, table.size() - 1, 9);
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = lookup_plain(table, idx); do_not_optimize(r1); }, 7);
    double fast = median_ns([&] { r2 = lookup_prefetch(table, idx); do_not_optimize(r2); }, 7);
    report("09_prefetching", slow, fast, r1 == r2);
}
