// Pattern 6: short-circuiting. In `a && b`, b only runs if a is true, so put the cheap check
// that usually fails first and the expensive one second.
#include "bench.hpp"

// Expensive risk check (stands in for a credit/limit lookup).
__attribute__((noinline)) static bool passes_risk_check(uint64_t qty) {
    uint64_t h = qty;
    for (int i = 0; i < 20; ++i) h = h * 6364136223846793005ULL + 1442695040888963407ULL;
    return (h & 1) == 0 || qty < 1000000;
}
// Cheap check: is the order for a symbol we trade? (false for most messages)
static inline bool is_our_symbol(uint64_t sym) { return sym % 10 == 0; }

int main() {
    auto sym = random_input(1 << 20, 0, 1000, 3);
    auto qty = random_input(1 << 20, 1, 500000, 4);
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { uint64_t c = 0; for (size_t i = 0; i < sym.size(); ++i) if (passes_risk_check(qty[i]) && is_our_symbol(sym[i])) ++c; r1 = c; do_not_optimize(r1); });
    double fast = median_ns([&] { uint64_t c = 0; for (size_t i = 0; i < sym.size(); ++i) if (is_our_symbol(sym[i]) && passes_risk_check(qty[i])) ++c; r2 = c; do_not_optimize(r2); });
    report("06_short_circuit", slow, fast, r1 == r2);
}
