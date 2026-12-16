---
id: text_parsing
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Slow text parsing

**Why it's slow:** std::stringstream, std::stod/stoi/atof and std::getline allocate, are locale-aware and check for errors in slow ways; parsing market data with them costs microseconds per message.

**Fix:** Parse with std::from_chars (no allocation, no locale) over a std::string_view, or a hand-written fixed-format parser.

**How to spot it in code:** std::stringstream / istringstream, std::stod, std::stoi, atof, sscanf or getline used to parse each message.

**Caveat:** std::from_chars for floating point needs a recent standard library (GCC 11+); check the toolchain.

**Benchmark:** `examples/stringstream_parser.cpp` (demo snippet)
