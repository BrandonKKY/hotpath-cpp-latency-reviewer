// Pattern 3: constexpr. Work that only depends on constants (here a factorial table used to
// scale values) is done by the compiler, so the hot path does a table lookup instead of a loop.
#include "bench.hpp"
#include <array>

// Runtime factorial: a loop executed on every call. noinline mimics a function in another file.
__attribute__((noinline)) static uint64_t factorial_runtime(uint64_t n) {
    uint64_t r = 1;
    for (uint64_t i = 2; i <= n; ++i) r *= i;
    return r;
}

// Compile-time factorial table: all 21 values are baked into the binary.
constexpr std::array<uint64_t, 21> make_table() {
    std::array<uint64_t, 21> t{};
    t[0] = 1;
    for (size_t i = 1; i < t.size(); ++i) t[i] = t[i - 1] * i;
    return t;
}
constexpr auto kFactorial = make_table();
static_assert(kFactorial[10] == 3628800, "computed by the compiler");

int main() {
    auto in = random_input(1 << 20, 0, 20);
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { uint64_t s = 0; for (auto x : in) s += factorial_runtime(x); r1 = s; do_not_optimize(r1); });
    double fast = median_ns([&] { uint64_t s = 0; for (auto x : in) s += kFactorial[x]; r2 = s; do_not_optimize(r2); });
    report("03_constexpr", slow, fast, r1 == r2);
}
