#include <cstdint>
#include <memory>
#include <vector>

struct Pricer {
    virtual ~Pricer() = default;
    virtual uint64_t price(uint64_t v) const = 0;
};
struct Mid : Pricer {
    uint64_t price(uint64_t v) const override { return v >> 1; }
};
struct Edge : Pricer {
    uint64_t price(uint64_t v) const override { return (v >> 1) + 3; }
};

// Prices each message with one of two pricing models picked by its low bit.
uint64_t run(const std::vector<uint64_t>& input) {
    std::unique_ptr<Pricer> pricers[2] = {std::make_unique<Mid>(), std::make_unique<Edge>()};
    uint64_t total = 0;
    for (uint64_t v : input) total += pricers[v & 1]->price(v);
    return total;
}
