#include <cstdint>
#include <string>
#include <vector>

// Sums the low byte of each tick, building an error text for bad ticks.
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t total = 0, errors = 0;
    for (size_t i = 0; i < input.size(); ++i) {
        uint64_t v = input[i];
        if ((v & 0xFF) == 0) {
            std::string err = "bad tick at " + std::to_string(i);
            errors += err.size();
            continue;
        }
        total += v & 0xFF;
    }
    return total + errors;
}
