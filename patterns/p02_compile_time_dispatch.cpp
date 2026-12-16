// Pattern 2: compile-time dispatch. Replace virtual calls on a mixed list of objects with
// templates (CRTP-style static polymorphism) over type-sorted batches, so calls inline.
#include "bench.hpp"
#include <memory>

struct PricerBase { virtual ~PricerBase() = default; virtual uint64_t price(uint64_t x) const = 0; };
struct LinearPricer : PricerBase { uint64_t price(uint64_t x) const override { return x * 3 + 1; } };
struct ShiftPricer  : PricerBase { uint64_t price(uint64_t x) const override { return (x << 1) ^ 7; } };

// Static-dispatch versions: same maths, no vtable; the compiler sees the concrete type.
struct LinearStatic { uint64_t price(uint64_t x) const { return x * 3 + 1; } };
struct ShiftStatic  { uint64_t price(uint64_t x) const { return (x << 1) ^ 7; } };

// Slow: one virtual call per element through a base pointer chosen at runtime.
static uint64_t run_virtual(const std::vector<std::unique_ptr<PricerBase>>& ps, const std::vector<uint64_t>& in) {
    uint64_t s = 0;
    for (size_t i = 0; i < in.size(); ++i) s += ps[i]->price(in[i]);
    return s;
}

// Fast: a template loop per concrete type; the call is resolved at compile time and inlined.
template <class P>
static uint64_t run_static(const P& p, const std::vector<uint64_t>& in) {
    uint64_t s = 0;
    for (auto x : in) s += p.price(x);
    return s;
}

int main() {
    const size_t n = 1 << 20;
    auto in = random_input(n, 0, 1 << 30);
    auto kind = random_input(n, 0, 1, 7);
    std::vector<std::unique_ptr<PricerBase>> ps;
    std::vector<uint64_t> lin_in, shf_in;  // the "fast" design keeps one batch per type
    for (size_t i = 0; i < n; ++i) {
        if (kind[i]) { ps.push_back(std::make_unique<LinearPricer>()); lin_in.push_back(in[i]); }
        else         { ps.push_back(std::make_unique<ShiftPricer>());  shf_in.push_back(in[i]); }
    }
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = run_virtual(ps, in); do_not_optimize(r1); });
    double fast = median_ns([&] { r2 = run_static(LinearStatic{}, lin_in) + run_static(ShiftStatic{}, shf_in); do_not_optimize(r2); });
    report("02_compile_time_dispatch", slow, fast, r1 == r2);
}
