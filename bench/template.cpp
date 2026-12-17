// bench/template.cpp: the fixed harness verify.py links with each version (original or rewrite) of run().
// It runs run() on the same seeded inputs, prints one result line per input, then the median time and a
// checksum of every timed result. verify.py accepts only exactly these lines (anything else = tampered).
// Built with -DTIME_N=... -DREPS=... from verify.py; bench.hpp comes from patterns/ (-I patterns).
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <vector>

#include "bench.hpp"

#ifdef _WIN32
#include <io.h>
#define DUP _dup
#define FDOPEN _fdopen
static const char* NULL_DEVICE = "NUL";
#else
#include <unistd.h>
#define DUP dup
#define FDOPEN fdopen
static const char* NULL_DEVICE = "/dev/null";
#endif

#ifndef TIME_N
#define TIME_N 65536
#endif
#ifndef REPS
#define REPS 15
#endif

uint64_t run(const std::vector<uint64_t>& input);  // defined by the snippet

static const uint64_t MAX_VALUE = (1ULL << 32) - 1;  // inputs are in [0, 2^32)

// Runs run() on one input and prints START before and CASE after, so a crash shows which input caused it.
static uint64_t run_case(FILE* results, const char* name, const std::vector<uint64_t>& input) {
    std::fprintf(results, "START|%s\n", name);
    std::fflush(results);
    uint64_t r = run(input);
    std::fprintf(results, "CASE|%s|%llu\n", name, static_cast<unsigned long long>(r));
    std::fflush(results);
    return r;
}

int main() {
    // Keep the real stdout for our lines only; whatever the snippet prints goes to the null device,
    // so it can't forge or garble a CASE line. A sanitizer build (-DHOTPATH_SANITIZE) keeps stderr, where
    // ASan/UBSan write their reports; printing a fake report there can only fail the snippet's own version.
    FILE* results = FDOPEN(DUP(1), "w");
    if (!results || !std::freopen(NULL_DEVICE, "w", stdout)) return 3;
#ifndef HOTPATH_SANITIZE
    if (!std::freopen(NULL_DEVICE, "w", stderr)) return 3;
#endif

    struct Case { const char* name; size_t n; uint32_t seed; };
    const Case cases[] = {{"n=0", 0, 1}, {"n=1", 1, 1}, {"n=7", 7, 2}, {"n=1000", 1000, 3}};
    for (const Case& c : cases) run_case(results, c.name, random_input(c.n, 0, MAX_VALUE, c.seed));

    // Edge cases random inputs almost never hit: order, repeats and the largest value (seeds 101+, not the timed 5..20).
    std::vector<uint64_t> sorted = random_input(1000, 0, MAX_VALUE, 101);
    std::sort(sorted.begin(), sorted.end());
    run_case(results, "sorted", sorted);
    run_case(results, "reverse-sorted", std::vector<uint64_t>(sorted.rbegin(), sorted.rend()));
    run_case(results, "all-equal", std::vector<uint64_t>(1000, 123456789));
    run_case(results, "all-max", std::vector<uint64_t>(1000, MAX_VALUE));
    run_case(results, "duplicates", random_input(1000, 0, 7, 102));  // values 0..7 only

    // Every timed call (1 warm-up + REPS) gets its own input, all alive at once so no two share an address,
    // and every result goes into a checksum (verify.py compares it). A run() that caches answers by size,
    // address or content never sees a repeat, so it can't fake a speed-up.
    char name[32];
    std::snprintf(name, sizeof name, "n=%d", TIME_N);
    run_case(results, name, random_input(TIME_N, 0, MAX_VALUE, 4));
    std::vector<std::vector<uint64_t>> timed;
    for (uint32_t seed = 5; seed < 5 + 1 + REPS; ++seed) timed.push_back(random_input(TIME_N, 0, MAX_VALUE, seed));
    size_t call = 0;
    uint64_t checksum = 0;
    double ns = median_ns([&] {
        uint64_t r = run(timed[call++ % timed.size()]);  // % only guards the index; each input is used once
        checksum = checksum * 31 + r;
        do_not_optimize(r);
    }, REPS);
    std::fprintf(results, "TIME|%.0f|%llu\n", ns, static_cast<unsigned long long>(checksum));
    std::fflush(results);
    return 0;
}
