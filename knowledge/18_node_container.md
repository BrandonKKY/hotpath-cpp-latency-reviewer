---
id: node_container
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Node-based container where a flat one would do

**Why it's slow:** std::map, std::set and std::list allocate one node per element and chase pointers on every lookup, so each step is a likely cache miss.

**Fix:** Use a flat layout: std::vector (sorted, binary search), a fixed array indexed by price level / id, or a flat hash map.

**How to spot it in code:** std::map / std::set / std::list on the hot path, especially keyed by small integers or price ticks; std::map<double, ...> order books.

**Caveat:** Flat sorted vectors make inserts in the middle O(n); fine for small or append-mostly data, bad for large random inserts.

**Benchmark:** `examples/map_orderbook.cpp` (demo snippet)
