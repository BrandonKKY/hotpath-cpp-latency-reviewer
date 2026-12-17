#include <cstdint>
#include <sstream>
#include <string>
#include <vector>

// Writes the low 16 bits as CSV, then parses it back and sums the fields.
uint64_t run(const std::vector<uint64_t>& input) {
    std::string csv;
    for (uint64_t v : input) {
        csv += std::to_string(v & 0xFFFF);
        csv += ',';
    }
    std::istringstream ss(csv);
    std::string field;
    uint64_t total = 0;
    while (std::getline(ss, field, ',')) total += std::stoull(field);
    return total;
}
