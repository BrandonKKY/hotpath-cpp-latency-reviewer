#include <cstdint>
#include <vector>

[[gnu::cold, gnu::noinline]] static uint64_t on_bad_tick(size_t i) { return i * 2 + 1; }

// Sums the low 16 bits of each tick; bad ticks go to a cold handler.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0, errors = 0;
    for (size_t i = 0; i < input.size(); ++i) {
        uint64_t v = input[i];
        if ((v & 0xFFFF) == 0) [[unlikely]] {
            errors += on_bad_tick(i);
            continue;
        }
        total += v & 0xFFFF;
    }
    return total + errors;
}
