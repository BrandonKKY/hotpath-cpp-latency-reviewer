// Pattern 10: signed vs unsigned. A 32-bit unsigned index must wrap at 2^32, so the compiler
// can't freely widen it to a 64-bit pointer offset; a signed int (overflow is UB) or size_t can.
#include "bench.hpp"

// Slow: 32-bit unsigned index with a stride; wrap-around rules block address simplification.
__attribute__((noinline)) static uint64_t strided_unsigned(const uint64_t* a, unsigned n, unsigned stride) {
    uint64_t s = 0;
    for (unsigned i = 0; i < n; ++i) s += a[i * stride];
    return s;
}

// Fast: signed index; the compiler may assume no overflow and use a simple pointer increment.
__attribute__((noinline)) static uint64_t strided_signed(const uint64_t* a, int n, int stride) {
    uint64_t s = 0;
    for (int i = 0; i < n; ++i) s += a[i * stride];
    return s;
}

int main() {
    const int stride = 2, n = 1 << 12;  // small enough to stay in cache, so index maths (not memory) dominates
    auto a = random_input(size_t(n) * stride, 0, 1000, 11);
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = strided_unsigned(a.data(), n, stride); do_not_optimize(r1); }, 301);
    double fast = median_ns([&] { r2 = strided_signed(a.data(), n, stride); do_not_optimize(r2); }, 301);
    report("10_signed_vs_unsigned", slow, fast, r1 == r2);
}
