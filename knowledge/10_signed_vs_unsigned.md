---
id: signed_vs_unsigned
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Signed vs unsigned loop indices

**Why it's slow:** A 32-bit unsigned index must wrap at 2^32, which can stop the compiler widening it to a simple 64-bit pointer increment.

**Fix:** Use size_t or a signed int index for loop counters used in address arithmetic; avoid mixing signed and unsigned in comparisons.

**How to spot it in code:** for (unsigned i ...) used as a[i * stride], or signed/unsigned comparison warnings in hot loops.

**Caveat:** On modern x86 with GCC the difference is often within noise (as our benchmark shows); treat it as low priority.

**Benchmark:** `patterns/p10_*.cpp` (run `python patterns/run_patterns.py p10`).
