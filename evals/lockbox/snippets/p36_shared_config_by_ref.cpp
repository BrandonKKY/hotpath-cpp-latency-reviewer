#include <cstdint>
#include <memory>
#include <vector>

struct Config {
    uint64_t mult;
};

// Applies four shared multiplier configs to every message.
uint64_t run(const std::vector<uint64_t>& input) {
    std::vector<std::shared_ptr<Config>> configs;
    for (uint64_t m = 1; m <= 4; ++m) configs.push_back(std::make_shared<Config>(Config{m}));
    uint64_t total = 0;
    for (uint64_t v : input) {
        for (const auto& cfg : configs) total += (v & 0xFF) * cfg->mult;
    }
    return total;
}
