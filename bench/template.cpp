// bench/template.cpp: the fixed harness verify.py links with each version (original or rewrite) of run().
// It runs run() on the same seeded inputs, prints one result line per input and the median time.
// Built with -DTIME_N=... -DREPS=... from verify.py; bench.hpp comes from patterns/ (-I patterns).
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
    // so it can't forge or garble a CASE line.
    FILE* results = FDOPEN(DUP(1), "w");
    if (!results || !std::freopen(NULL_DEVICE, "w", stdout) || !std::freopen(NULL_DEVICE, "w", stderr)) return 3;

    struct Case { const char* name; size_t n; uint32_t seed; };
    const Case cases[] = {{"n=0", 0, 1}, {"n=1", 1, 1}, {"n=7", 7, 2}, {"n=1000", 1000, 3}};
    for (const Case& c : cases) run_case(results, c.name, random_input(c.n, 0, MAX_VALUE, c.seed));

    const std::vector<uint64_t> timed = random_input(TIME_N, 0, MAX_VALUE, 4);
    char name[32];
    std::snprintf(name, sizeof name, "n=%d", TIME_N);
    run_case(results, name, timed);
    double ns = median_ns([&] { uint64_t r = run(timed); do_not_optimize(r); }, REPS);
    std::fprintf(results, "TIME|%.0f\n", ns);
    std::fflush(results);
    return 0;
}
