---
id: missing_reserve
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Vector growth without reserve

**Why it's slow:** push_back into a vector of known or bounded size reallocates and copies the whole buffer each time capacity runs out.

**Fix:** Call reserve(n) once before the loop, or size the vector up front and assign by index.

**How to spot it in code:** push_back/emplace_back in a loop whose count is known (input.size(), a constant) with no reserve before it.

**Caveat:** Over-reserving wastes memory; only reserve when the size is known or tightly bounded.

**Benchmark:** None: review-only, not measured by the run() harness yet.
