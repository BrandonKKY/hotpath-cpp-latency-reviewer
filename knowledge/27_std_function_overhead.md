---
id: std_function_overhead
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# std::function / type-erased callbacks

**Why it's slow:** std::function adds an indirect call that can't be inlined and may heap-allocate when it stores a large lambda.

**Fix:** Use templates or auto lambda parameters (static dispatch), a function pointer, or a small fixed-capacity callback type.

**How to spot it in code:** std::function members or parameters called per event; vectors of std::function handlers in the hot loop.

**Caveat:** Templates increase code size and compile time; fine for a few hot call sites, not for every callback.

**Benchmark:** None: review-only, not measured by the run() harness yet.
