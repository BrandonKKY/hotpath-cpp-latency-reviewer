---
id: heap_alloc_in_loop
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Heap allocation on the hot path

**Why it's slow:** new/malloc (and anything that allocates: std::string, std::vector, std::to_string, make_shared) inside a per-event loop costs an allocator call, possible locking and cache misses on every iteration, with rare very slow calls that hurt tail latency.

**Fix:** Allocate once up front: reuse buffers, preallocate a pool or arena, store objects by value in a contiguous container.

**How to spot it in code:** new, malloc, make_unique/make_shared, std::string or std::vector construction inside a loop or per-message handler.

**Caveat:** Small-string optimisation makes very short strings allocation-free; measure before assuming.

**Benchmark:** `examples/map_orderbook.cpp` (demo snippet)
