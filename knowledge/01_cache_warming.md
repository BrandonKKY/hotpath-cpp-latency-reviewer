---
id: cache_warming
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Cache warming

**Why it's slow:** Data the hot path needs has gone cold in cache after idle time, so the first events after a quiet period pay for cache misses.

**Fix:** Touch (read) the tables and objects the hot path uses during idle time or on a timer, so they stay resident in cache when the next order arrives.

**How to spot it in code:** Hot path reads lookup tables / order objects that are only touched when an event arrives; latency spikes on the first message after a quiet period.

**Caveat:** Warming code must not run on the hot path itself, and it can evict other useful data if the warmed set is bigger than the cache.

**Benchmark:** `patterns/p01_*.cpp` (run `python patterns/run_patterns.py p01`).
