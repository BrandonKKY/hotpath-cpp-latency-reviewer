---
id: loop_unrolling
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Loop unrolling with independent accumulators

**Why it's slow:** A reduction like `s += x[i]` on doubles is a serial dependency chain: each add waits for the previous one (the compiler can't reorder FP adds without -ffast-math).

**Fix:** Unroll by 4 or 8 with separate partial sums, then combine them at the end.

**How to spot it in code:** Floating-point sums, dot products or running notional totals over arrays with one accumulator.

**Caveat:** Results can differ in the last bits because the order of additions changes; check within a tolerance.

**Benchmark:** `patterns/p05_*.cpp` (run `python patterns/run_patterns.py p05`).
