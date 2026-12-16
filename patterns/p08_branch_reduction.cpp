// Pattern 8: branch reduction. Several unpredictable if-checks are combined into one error
// bitmask with no branches, then tested once.
#include "bench.hpp"

struct Order { uint64_t px, qty, side, flags; };

// Slow: one branch per validation rule; random data makes them hard to predict.
__attribute__((noinline)) static uint64_t validate_branchy(const std::vector<Order>& os) {
    uint64_t ok = 0;
    for (const auto& o : os) {
        if (o.px == 0) continue;
        if (o.qty > 900) continue;
        if (o.side > 1) continue;
        if (o.flags & 4) continue;
        ++ok;
    }
    return ok;
}

// Fast: build an error mask with plain arithmetic and add (mask == 0) instead of branching.
__attribute__((noinline)) static uint64_t validate_mask(const std::vector<Order>& os) {
    uint64_t ok = 0;
    for (const auto& o : os) {
        uint64_t err = uint64_t(o.px == 0) | (uint64_t(o.qty > 900) << 1) | (uint64_t(o.side > 1) << 2) | (o.flags & 4);
        ok += (err == 0);
    }
    return ok;
}

int main() {
    auto a = random_input(1 << 20, 0, 3, 1), b = random_input(1 << 20, 1, 1000, 2);
    auto c = random_input(1 << 20, 0, 2, 3), d = random_input(1 << 20, 0, 7, 4);
    std::vector<Order> os(a.size());
    for (size_t i = 0; i < os.size(); ++i) os[i] = {a[i], b[i], c[i], d[i]};
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = validate_branchy(os); do_not_optimize(r1); });
    double fast = median_ns([&] { r2 = validate_mask(os); do_not_optimize(r2); });
    report("08_branch_reduction", slow, fast, r1 == r2);
}
