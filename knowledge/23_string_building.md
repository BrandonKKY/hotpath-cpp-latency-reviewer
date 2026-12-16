---
id: string_building
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# String building on the hot path

**Why it's slow:** std::to_string, operator+ concatenation and std::format/ostringstream create temporary strings and allocate on every message.

**Fix:** Write into a preallocated char buffer (std::to_chars), reuse one std::string with reserve, or avoid building text at all on the hot path.

**How to spot it in code:** std::to_string, string + string, or ostringstream inside a loop or per-event handler.

**Caveat:** Building text is often only needed for logging; move it off the hot path instead of optimising it.

**Benchmark:** `examples/stringstream_parser.cpp` (demo snippet)
