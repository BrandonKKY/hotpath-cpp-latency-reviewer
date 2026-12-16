---
id: expensive_division
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Division and modulo by runtime values

**Why it's slow:** Integer division and % by a value unknown at compile time take tens of cycles, versus about one cycle for shifts and masks.

**Fix:** Make the divisor a compile-time constant, use a power of two with & (n - 1), or multiply by a precomputed reciprocal.

**How to spot it in code:** x / n or x % n inside a loop where n is a variable (ring buffer index % capacity, tick size division).

**Caveat:** Masking only equals % for powers of two and non-negative values.

**Benchmark:** None: review-only, not measured by the run() harness yet.
