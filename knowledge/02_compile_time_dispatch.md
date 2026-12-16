---
id: compile_time_dispatch
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Compile-time dispatch (templates/CRTP instead of virtual)

**Why it's slow:** Virtual calls go through a vtable pointer, can't be inlined, and mixed object types in one loop defeat branch prediction and vectorisation.

**Fix:** Make the concrete type known at compile time with templates or CRTP, and process objects in batches of one type so calls are inlined.

**How to spot it in code:** virtual function called per message or per element in a hot loop; std::vector<std::unique_ptr<Base>> iterated on the fast path.

**Caveat:** Code size grows with each instantiation; only worth it where the set of types is known at build time.

**Benchmark:** `patterns/p02_*.cpp` (run `python patterns/run_patterns.py p02`).
