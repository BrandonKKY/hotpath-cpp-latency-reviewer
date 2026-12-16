// Pattern 5: loop unrolling with independent accumulators. A floating-point sum has a serial
// dependency (each add waits for the previous one); four accumulators let the CPU overlap adds.
#include "bench.hpp"

// Slow: one accumulator, so every addition depends on the previous one.
static double notional_simple(const std::vector<double>& px) {
    double s = 0;
    for (size_t i = 0; i < px.size(); ++i) s += px[i];
    return s;
}

// Fast: unrolled by 4 with 4 independent partial sums, combined at the end.
static double notional_unrolled(const std::vector<double>& px) {
    double s0 = 0, s1 = 0, s2 = 0, s3 = 0;
    size_t i = 0, n = px.size();
    for (; i + 4 <= n; i += 4) { s0 += px[i]; s1 += px[i + 1]; s2 += px[i + 2]; s3 += px[i + 3]; }
    for (; i < n; ++i) s0 += px[i];
    return (s0 + s1) + (s2 + s3);
}

int main() {
    auto raw = random_input(1 << 16, 1, 100000);
    std::vector<double> px(raw.begin(), raw.end());
    for (auto& p : px) p /= 100.0;
    double r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = notional_simple(px); do_not_optimize(r1); }, 101);
    double fast = median_ns([&] { r2 = notional_unrolled(px); do_not_optimize(r2); }, 101);
    report("05_loop_unrolling", slow, fast, same_result(r1, r2, 1e-12));  // reordering changes rounding slightly
}
