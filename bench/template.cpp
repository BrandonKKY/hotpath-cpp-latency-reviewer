// bench/template.cpp: the fixed harness verify.py links with each version (original or rewrite) of run().
// It runs run() on the same seeded inputs, prints one result line per input, then a checksum of every timed
// result and each timed call's time. verify.py accepts only exactly these lines (anything else = tampered).
// Built with -DTIME_N=... -DREPS=... from verify.py; bench.hpp comes from patterns/ (-I patterns).
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>

#include "bench.hpp"

#ifdef _WIN32
#include <io.h>
#ifndef NOMINMAX  // windows.h must not define min/max macros (bench.hpp uses std::max); libstdc++ may set it
#define NOMINMAX
#endif
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#define DUP _dup
#define FDOPEN _fdopen
static const char* NULL_DEVICE = "NUL";
#else
#include <sched.h>
#include <unistd.h>
#define DUP dup
#define FDOPEN fdopen
static const char* NULL_DEVICE = "/dev/null";
#endif

#ifdef PIN_CORE
// Pins this thread to one CPU core (-DPIN_CORE=N from verify.py) so the timed calls don't migrate; true if it worked.
static bool pin_to_core(int core) {
#ifdef _WIN32
    return SetThreadAffinityMask(GetCurrentThread(), DWORD_PTR(1) << core) != 0;
#else
    cpu_set_t set;
    CPU_ZERO(&set);
    CPU_SET(core, &set);
    return sched_setaffinity(0, sizeof set, &set) == 0;
#endif
}
#endif

#ifndef TIME_N
#define TIME_N 65536
#endif
#ifndef REPS
#define REPS 15
#endif
#ifndef GEN_CASES
#define GEN_CASES 100
#endif
#ifndef GEN_SEED
#define GEN_SEED 1
#endif

uint64_t run(const std::vector<uint64_t>& input);  // defined by the snippet

static const uint64_t MAX_VALUE = (1ULL << 32) - 1;  // inputs are in [0, 2^32)

// splitmix64: a tiny generator whose output is the same on every compiler (std distributions aren't).
static uint64_t mix(uint64_t& state) {
    uint64_t z = (state += 0x9E3779B97F4A7C15ULL);
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ULL;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBULL;
    return z ^ (z >> 31);
}

// Generated input number k (property-based): its size and value profile come from GEN_SEED and k, so verify.py
// can name the profile and rebuild the same input to shrink a failure. Values stay in [0, 2^32) like the others.
static std::vector<uint64_t> gen_input(uint64_t k, int* profile_out) {
    uint64_t state = GEN_SEED * 0x100000001B3ULL + k;
    const uint64_t pick = mix(state) % 10;
    const size_t n = pick == 0 ? 0 : pick == 1 ? 1 : pick == 2 ? 2 + mix(state) % 2
                   : pick <= 5 ? 4 + mix(state) % 61 : pick <= 8 ? 65 + mix(state) % 960 : 1025 + mix(state) % 3072;
    const int profile = static_cast<int>(mix(state) % 10);
    const uint64_t one = mix(state) & MAX_VALUE;
    std::vector<uint64_t> v(n);
    for (size_t i = 0; i < n; ++i) {
        const uint64_t r = mix(state);
        switch (profile) {
            case 0: v[i] = r & MAX_VALUE; break;                          // uniform
            case 1: v[i] = r % 16; break;                                 // small values, many repeats
            case 2: v[i] = MAX_VALUE - r % 16; break;                     // near the largest value
            case 3: v[i] = one; break;                                    // all equal
            case 4: case 5: v[i] = r & MAX_VALUE; break;                  // sorted / reverse-sorted below
            case 6: v[i] = (i % 2) ? MAX_VALUE : 0; break;                // alternating extremes
            case 7: v[i] = 1ULL << (r % 32); break;                       // powers of two
            case 8: v[i] = (r % 16 == 0) ? (r >> 8) & MAX_VALUE : 0; break;  // mostly zero, rare spikes
            default: v[i] = (i > 0 && r % 2) ? v[i - 1] : r & MAX_VALUE;   // runs of repeats
        }
    }
    if (profile == 4) std::sort(v.begin(), v.end());
    if (profile == 5) std::sort(v.rbegin(), v.rend());
    *profile_out = profile;
    return v;
}

// Synthetic market-data-shaped input (made up, not a recorded feed): values sit within 4 of a centre that drifts
// by up to 16 per burst, each burst repeats one value 1-16 times, and 1 burst in 64 jumps the centre anywhere.
static std::vector<uint64_t> market_input(size_t n, uint64_t seed) {
    // Not seed * mix's own step: seed k+1 would then be seed k's stream one draw on, i.e. a shifted copy.
    uint64_t state = seed * 0x100000001B3ULL + 0x6D61726BULL;
    state ^= mix(state);
    uint64_t centre = mix(state) & MAX_VALUE;
    std::vector<uint64_t> v(n);
    size_t i = 0;
    while (i < n) {
        const uint64_t r = mix(state);
        if (r % 64 == 0) centre = mix(state) & MAX_VALUE;              // rare jump, like a gap in the price
        else centre = (centre + (r >> 8) % 33 - 16) & MAX_VALUE;       // small drift, -16..+16
        const uint64_t level = (centre + (r >> 40) % 9 - 4) & MAX_VALUE;  // a level near the centre
        for (uint64_t b = 0, burst = 1 + (r >> 20) % 16; b < burst && i < n; ++b) v[i++] = level;
    }
    return v;
}

// The input for the n=TIME_N case and the timed calls: uniform random, or market-shaped with -DTIME_MARKET.
static std::vector<uint64_t> timed_input(uint32_t seed) {
#ifdef TIME_MARKET
    return market_input(TIME_N, seed);
#else
    return random_input(TIME_N, 0, MAX_VALUE, seed);
#endif
}

// Runs run() on one input and prints START before and CASE after, so a crash shows which input caused it.
static uint64_t run_case(FILE* results, const char* name, const std::vector<uint64_t>& input) {
    std::fprintf(results, "START|%s\n", name);
    std::fflush(results);
    uint64_t r = run(input);
    std::fprintf(results, "CASE|%s|%llu\n", name, static_cast<unsigned long long>(r));
    std::fflush(results);
    return r;
}

int main(int argc, char** argv) {
    // Keep the real stdout for our lines only; whatever the snippet prints goes to the null device,
    // so it can't forge or garble a CASE line. A sanitizer build (-DHOTPATH_SANITIZE) keeps stderr, where
    // ASan/UBSan write their reports; printing a fake report there can only fail the snippet's own version.
#ifdef PIN_CORE
    pin_to_core(PIN_CORE);  // best effort: if the OS refuses, timing is just unpinned (verify.py never claims more)
#endif
    FILE* results = FDOPEN(DUP(1), "w");
    if (!results || !std::freopen(NULL_DEVICE, "w", stdout)) return 3;
#ifndef HOTPATH_SANITIZE
    if (!std::freopen(NULL_DEVICE, "w", stderr)) return 3;
#endif

    // Shrink mode (verify.py, after a generated input failed): "--one K M" runs only the first M values of
    // generated input K and prints them (the first 16) and the result.
    if (argc == 4 && std::strcmp(argv[1], "--one") == 0) {
        int profile = 0;
        std::vector<uint64_t> v = gen_input(std::strtoull(argv[2], nullptr, 10), &profile);
        const size_t m = std::strtoull(argv[3], nullptr, 10);
        if (m < v.size()) v.resize(m);
        std::fprintf(results, "INPUT|%d|%llu|", profile, static_cast<unsigned long long>(v.size()));
        for (size_t i = 0; i < v.size() && i < 16; ++i)
            std::fprintf(results, "%s%llu", i ? "," : "", static_cast<unsigned long long>(v[i]));
        std::fprintf(results, "\n");
        std::fflush(results);
        std::fprintf(results, "ONE|%llu\n", static_cast<unsigned long long>(run(v)));
        std::fflush(results);
        return 0;
    }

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

    // Property-based inputs: GEN_CASES generated ones, a new GEN_SEED per check (verify.py records it).
    for (uint64_t k = 0; k < GEN_CASES; ++k) {
        int profile = 0;
        char gen_name[32];
        std::snprintf(gen_name, sizeof gen_name, "gen-%llu", static_cast<unsigned long long>(k));
        run_case(results, gen_name, gen_input(k, &profile));
    }

    // Every timed call (1 warm-up + REPS) gets its own input, all alive at once so no two share an address,
    // and every result goes into a checksum (verify.py compares it). A run() that caches answers by size,
    // address or content never sees a repeat, so it can't fake a speed-up.
    char name[32];
    std::snprintf(name, sizeof name, "n=%d", TIME_N);
    run_case(results, name, timed_input(4));
    std::vector<std::vector<uint64_t>> timed;
    for (uint32_t seed = 5; seed < 5 + 1 + REPS; ++seed) timed.push_back(timed_input(seed));
    size_t call = 0;
    uint64_t checksum = 0;
    const std::vector<double> ns = sample_ns([&] {
        uint64_t r = run(timed[call++ % timed.size()]);  // % only guards the index; each input is used once
        checksum = checksum * 31 + r;
        do_not_optimize(r);
    }, REPS);
    // TIME|checksum|t1,...,tREPS: every timed call's nanoseconds, so verify.py can pool them for median and tail.
    std::fprintf(results, "TIME|%llu|", static_cast<unsigned long long>(checksum));
    for (size_t i = 0; i < ns.size(); ++i) std::fprintf(results, "%s%.0f", i ? "," : "", ns[i]);
    std::fprintf(results, "\n");
    std::fflush(results);
    return 0;
}
