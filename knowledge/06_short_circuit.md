---
id: short_circuit
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Short-circuit ordering

**Why it's slow:** In `a && b`, if the expensive check comes first it runs on every message even when the cheap check would have rejected it.

**Fix:** Order conditions so the cheapest and most likely to fail is first.

**How to spot it in code:** An expensive function call (risk check, map lookup) on the left of && or || with a cheap filter on the right.

**Caveat:** Only valid if the checks have no side effects that must always happen.

**Benchmark:** `patterns/p06_*.cpp` (run `python patterns/run_patterns.py p06`).
