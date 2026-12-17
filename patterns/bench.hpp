// bench.hpp: tiny header-only timing harness shared by every pattern file (no external libraries).
#pragma once
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <random>
#include <vector>

// Stops the compiler from deleting a computation whose result is otherwise unused.
template <class T>
inline void do_not_optimize(T const& value) { asm volatile("" : : "r,m"(value) : "memory"); }

// Runs f() once untimed (warm-up), then `reps` timed times; returns each call's wall time in nanoseconds, in order.
template <class F>
std::vector<double> sample_ns(F&& f, int reps = 15) {
    std::vector<double> t;
    t.reserve(reps);
    f();  // one untimed warm-up run
    for (int r = 0; r < reps; ++r) {
        auto a = std::chrono::steady_clock::now();
        f();
        auto b = std::chrono::steady_clock::now();
        t.push_back(std::chrono::duration<double, std::nano>(b - a).count());
    }
    return t;
}

// Runs f() `reps` times and returns the median wall time in nanoseconds.
template <class F>
double median_ns(F&& f, int reps = 15) {
    std::vector<double> t = sample_ns(f, reps);
    std::nth_element(t.begin(), t.begin() + reps / 2, t.end());
    return t[reps / 2];
}

// Returns true when two results match exactly (integers) or within a relative tolerance (floating point).
inline bool same_result(double slow, double fast, double rel_tol = 0.0) {
    if (rel_tol == 0.0) return slow == fast;
    return std::fabs(slow - fast) <= rel_tol * std::max(1.0, std::fabs(slow));
}

// Prints one machine-readable line that run_patterns.py parses: RESULT|id|slow_ns|fast_ns|speedup|PASS/FAIL.
inline void report(const char* id, double slow_ns, double fast_ns, bool same) {
    std::printf("RESULT|%s|%.0f|%.0f|%.2f|%s\n", id, slow_ns, fast_ns, slow_ns / fast_ns, same ? "PASS" : "FAIL");
}

// Fills a vector with deterministic pseudo-random integers in [lo, hi] so every run sees the same input.
inline std::vector<uint64_t> random_input(size_t n, uint64_t lo, uint64_t hi, uint32_t seed = 42) {
    std::mt19937_64 rng(seed);
    std::uniform_int_distribution<uint64_t> d(lo, hi);
    std::vector<uint64_t> v(n);
    for (auto& x : v) x = d(rng);
    return v;
}
