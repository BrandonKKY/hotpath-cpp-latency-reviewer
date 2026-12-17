#include <cstdint>
#include <vector>

static uint64_t table[1u << 22];  // 32 MB, filled on the first call
static bool table_ready = false;

// Looks every message up in a 32 MB hash table and sums the entries.
uint64_t run(const std::vector<uint64_t>& input) {
    if (!table_ready) {
        for (size_t i = 0; i < (1u << 22); ++i) table[i] = i * 2654435761u;
        table_ready = true;
    }
    uint64_t total = 0;
    for (uint64_t v : input) total += table[(v * 0x9E3779B97F4A7C15ull) >> 42];
    return total;
}
