---
id: slowpath_removal
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Slow-path removal (cold error handling)

**Why it's slow:** Rare error-handling code (logging, string formatting, exceptions) sits inline in the hot loop, bloating it and polluting the instruction cache.

**Fix:** Move rare-case code into a separate noinline/[[gnu::cold]] function and mark the branch unlikely ([[unlikely]] or __builtin_expect).

**How to spot it in code:** snprintf/std::string/iostream/throw inside a hot loop guarded by a rarely true if.

**Caveat:** Gains are small when the loop is memory-bound; matters most for tight loops and code size.

**Benchmark:** `patterns/p07_*.cpp` (run `python patterns/run_patterns.py p07`).
