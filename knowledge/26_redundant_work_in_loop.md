---
id: redundant_work_in_loop
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Redundant work inside a loop

**Why it's slow:** Work whose result doesn't change between iterations (size(), strlen, a lookup, a division by a constant, a function call the compiler can't see through) is recomputed every iteration.

**Fix:** Hoist loop-invariant work above the loop and keep the result in a local variable.

**How to spot it in code:** Calls like strlen(s), container lookups or config reads inside a loop condition or body with unchanged arguments.

**Caveat:** The compiler hoists simple cases itself at -O2; it can't when the call might have side effects or aliasing is possible.

**Benchmark:** None: review-only, not measured by the run() harness yet.
