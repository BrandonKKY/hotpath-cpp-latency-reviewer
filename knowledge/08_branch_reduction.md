---
id: branch_reduction
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Branch reduction (error bitmask)

**Why it's slow:** Several unpredictable if-checks on random data cause branch mispredictions (~15-20 cycles each).

**Fix:** Compute all conditions as 0/1 values, OR them into one error mask, and test it once (or add it arithmetically).

**How to spot it in code:** Chains of validation ifs with early continue/return on order fields, where the outcomes are hard to predict.

**Caveat:** Branchless code always evaluates every condition; if one check is expensive and usually fails first, keep it as a branch.

**Benchmark:** `patterns/p08_*.cpp` (run `python patterns/run_patterns.py p08`).
