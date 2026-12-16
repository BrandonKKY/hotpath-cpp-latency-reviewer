---
id: aos_vs_soa
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Array-of-structs layout for column scans

**Why it's slow:** Looping over one field of a big struct (array of structs) loads whole cache lines of fields you don't use.

**Fix:** Store hot fields in their own arrays (struct of arrays), or split hot and cold fields into separate structs.

**How to spot it in code:** A loop over a vector of large structs that only reads one or two fields (e.g. sum of order.qty over orders).

**Caveat:** If every loop uses most fields together, array-of-structs is already the better layout.

**Benchmark:** None: review-only, not measured by the run() harness yet.
