---
id: shared_ptr_copy
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# shared_ptr copies on the hot path

**Why it's slow:** Copying a std::shared_ptr does an atomic increment and later an atomic decrement; across threads this bounces the control block's cache line.

**Fix:** Pass const std::shared_ptr<T>& or a plain T& / T* when ownership isn't transferred; use unique_ptr or values when sharing isn't needed.

**How to spot it in code:** shared_ptr passed by value to functions called per event, or copied in range-for loops (for (auto p : ptrs)).

**Caveat:** If the callee really stores the pointer, take it by value and std::move it in.

**Benchmark:** None: review-only, not measured by the run() harness yet.
