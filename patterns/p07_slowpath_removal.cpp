// Pattern 7: slow-path removal. Rare error handling (formatting a log line) is moved into a
// separate cold, non-inlined function, keeping the hot loop small and the branch predicted.
#include "bench.hpp"
#include <cstring>

static char g_log[256];

// Slow: the error formatting sits inline inside the hot loop.
static uint64_t process_inline(const std::vector<uint64_t>& px) {
    uint64_t s = 0;
    for (size_t i = 0; i < px.size(); ++i) {
        if (px[i] == 0) {  // rare bad tick
            std::snprintf(g_log, sizeof g_log, "bad tick at %zu value %llu, rejecting order, check feed %s",
                          i, (unsigned long long)px[i], "A");
            s += std::strlen(g_log);
            continue;
        }
        s += px[i] * 3 + (px[i] >> 2);
    }
    return s;
}

// Rare-case handler kept out of the hot path; `cold` tells GCC to place it away from hot code.
__attribute__((noinline, cold)) static uint64_t handle_bad_tick(size_t i, uint64_t v) {
    std::snprintf(g_log, sizeof g_log, "bad tick at %zu value %llu, rejecting order, check feed %s",
                  i, (unsigned long long)v, "A");
    return std::strlen(g_log);
}

// Fast: the hot loop only tests a flag and calls the cold handler when it is (rarely) needed.
static uint64_t process_slowpath_removed(const std::vector<uint64_t>& px) {
    uint64_t s = 0;
    for (size_t i = 0; i < px.size(); ++i) {
        if (__builtin_expect(px[i] == 0, 0)) { s += handle_bad_tick(i, px[i]); continue; }
        s += px[i] * 3 + (px[i] >> 2);
    }
    return s;
}

int main() {
    auto px = random_input(1 << 14, 0, 20000, 5);  // about 1 in 20k ticks is 0
    uint64_t r1 = 0, r2 = 0;
    double slow = median_ns([&] { r1 = process_inline(px); do_not_optimize(r1); }, 301);
    double fast = median_ns([&] { r2 = process_slowpath_removed(px); do_not_optimize(r2); }, 301);
    report("07_slowpath_removal", slow, fast, r1 == r2);
}
