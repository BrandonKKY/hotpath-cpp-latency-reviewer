// Pattern 11: don't mix float and double. `x * 1.0001` with float x converts every element to
// double and back; using a float literal keeps the whole loop in float (twice as many SIMD lanes).
#include "bench.hpp"

// Slow: double literal forces float -> double -> float conversions on every element.
__attribute__((noinline)) static void scale_mixed(std::vector<float>& px) {
    for (auto& p : px) p = p * 1.0001 + 0.5;
}

// Fast: float literals, so the loop stays in single precision.
__attribute__((noinline)) static void scale_float(std::vector<float>& px) {
    for (auto& p : px) p = p * 1.0001f + 0.5f;
}

// Sums the vector so the two versions can be compared.
static double total(const std::vector<float>& v) { double s = 0; for (auto x : v) s += x; return s; }

int main() {
    auto raw = random_input(1 << 20, 100, 200000, 12);
    std::vector<float> base(raw.begin(), raw.end()), a = base, b = base;
    double slow = median_ns([&] { a = base; scale_mixed(a); do_not_optimize(a[0]); });
    double fast = median_ns([&] { b = base; scale_float(b); do_not_optimize(b[0]); });
    report("11_float_double_mixing", slow, fast, same_result(total(a), total(b), 1e-6));  // float vs double rounding differs slightly
}
