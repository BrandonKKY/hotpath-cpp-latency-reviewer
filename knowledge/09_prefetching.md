---
id: prefetching
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Software prefetching

**Why it's slow:** Random lookups into a large table miss cache; each miss stalls for ~100 ns while memory loads.

**Fix:** When the next addresses are known ahead of time, issue __builtin_prefetch a few iterations early so loads overlap with work.

**How to spot it in code:** Indexed or hashed lookups into tables much larger than cache, inside a loop that knows the upcoming indices.

**Caveat:** Wrong distance or prefetching data already in cache can make things slower; always benchmark (an early version of this benchmark was 0.79x).

**Benchmark:** `patterns/p09_*.cpp` (run `python patterns/run_patterns.py p09`).
