---
id: constexpr
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# constexpr / compile-time computation

**Why it's slow:** Values that depend only on constants (tables, scale factors, masks) are recomputed at runtime on every call.

**Fix:** Compute them with constexpr functions or tables so the compiler bakes the results into the binary.

**How to spot it in code:** Loops or maths over constant inputs inside the hot path, e.g. building powers of ten, factorials, CRC tables per call.

**Caveat:** Large constexpr tables increase binary size and compile time; the input must truly be known at compile time.

**Benchmark:** `patterns/p03_*.cpp` (run `python patterns/run_patterns.py p03`).
