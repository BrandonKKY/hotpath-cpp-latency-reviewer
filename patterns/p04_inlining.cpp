// Pattern 4: inlining. A tiny function called in a hot loop costs a call/return and blocks
// other optimisations; forcing it inline removes that overhead.
#include "bench.hpp"

// Slow: the compiler is told never to inline (like a small helper in another translation unit).
__attribute__((noinline)) static uint64_t mid_price_noinline(uint64_t bid, uint64_t ask) { return (bid + ask) >> 1; }
// Fast: the same helper, forced inline into the caller.
__attribute__((always_inline)) inline uint64_t mid_price_inline(uint64_t bid, uint64_t ask) { return (bid + ask) >> 1; }

int main() {
    auto bid = random_input(1 << 13, 1000, 2000, 1);
    auto ask = random_input(1 << 13, 2000, 3000, 2);
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { uint64_t s = 0; for (size_t i = 0; i < bid.size(); ++i) s += mid_price_noinline(bid[i], ask[i]); r1 = s; do_not_optimize(r1); }, 301);
    double fast = median_ns([&] { uint64_t s = 0; for (size_t i = 0; i < bid.size(); ++i) s += mid_price_inline(bid[i], ask[i]); r2 = s; do_not_optimize(r2); }, 301);
    report("04_inlining", slow, fast, r1 == r2);
}
