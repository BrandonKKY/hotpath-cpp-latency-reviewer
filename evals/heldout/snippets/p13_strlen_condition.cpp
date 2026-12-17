#include <cstdint>
#include <cstring>
#include <vector>

// Mixes each message with the venue name, one character at a time.
uint64_t run(const std::vector<uint64_t>& input) {
    const char* venue = "XNAS-OUCH-5.0";
    uint64_t total = 0;
    for (uint64_t v : input) {
        for (size_t i = 0; i < std::strlen(venue); ++i) total += (v >> i) & static_cast<uint64_t>(venue[i]);
    }
    return total;
}
