---
id: false_sharing
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# False sharing

**Why it's slow:** Two threads write different variables that sit in the same 64-byte cache line, so the line ping-pongs between cores even though no data is shared.

**Fix:** Align or pad per-thread data to its own cache line, e.g. alignas(std::hardware_destructive_interference_size) or alignas(64).

**How to spot it in code:** Arrays of per-thread counters or atomics next to each other; producer and consumer indices of a queue in the same struct without padding.

**Caveat:** Padding costs memory and can hurt if the variables are read together by one thread. The single-threaded run() harness can't measure this (review-only).

**Benchmark:** None: review-only, not measured by the run() harness yet.
