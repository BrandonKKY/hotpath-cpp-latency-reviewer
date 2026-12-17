#include <cstdint>
#include <vector>

// Divides every message by a power of ten picked from the message.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t pow10[20];
    pow10[0] = 1;
    for (int i = 1; i < 20; ++i) pow10[i] = pow10[i - 1] * 10;
    uint64_t total = 0;
    for (uint64_t v : input) total += v / pow10[v % 20];
    return total;
}
