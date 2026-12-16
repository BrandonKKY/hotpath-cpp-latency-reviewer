---
id: lock_free_atomic
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Lock-free atomics instead of a mutex

**Why it's slow:** Taking a std::mutex for a tiny update costs lock/unlock and can block a thread if the holder is descheduled.

**Fix:** Use std::atomic with fetch_add / compare_exchange and the weakest memory order that is correct.

**How to spot it in code:** std::mutex / lock_guard protecting a single counter or flag on the hot path.

**Caveat:** Atomics still contend on the same cache line; for multi-field state, a lock or a single-writer design may be clearer.

**Benchmark:** `patterns/p13_*.cpp` (run `python patterns/run_patterns.py p13`).
