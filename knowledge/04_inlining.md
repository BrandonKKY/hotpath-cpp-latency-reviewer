---
id: inlining
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Inlining small hot functions

**Why it's slow:** Calling a tiny function in a tight loop costs a call/return and hides the body from the optimiser.

**Fix:** Keep small hot helpers visible in headers and mark them inline; use always_inline sparingly for proven hot spots.

**How to spot it in code:** Small helpers (getters, mid-price, tick conversion) defined in a .cpp file and called per element, or marked noinline.

**Caveat:** Over-inlining bloats code and can hurt the instruction cache; measure first.

**Benchmark:** `patterns/p04_*.cpp` (run `python patterns/run_patterns.py p04`).
