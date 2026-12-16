# Low-latency C++ patterns (from Bilokon & Gunduz, 2023)

Before/after benchmarks for the 14 techniques in *C++ Design Patterns for Low-latency Applications
Including High-frequency Trading* (arXiv:2309.04259); the paper's own code is at github.com/0burak/imperial_hft.
Every file has a `slow` and a `fast` version of the same trading-flavoured task, **checks that both give
the same answer**, and prints the median time. No libraries are needed beyond g++.

| File | Pattern | Trading-flavoured task |
|---|---|---|
| p01 | Cache warming | Instrument-table lookups for a burst of orders after idle time |
| p02 | Compile-time dispatch | Pricers called through virtual vs templates on type-sorted batches |
| p03 | constexpr | Factorial table built at compile time vs computed per call |
| p04 | Inlining | Mid-price helper: noinline vs always_inline |
| p05 | Loop unrolling | Notional sum with 1 vs 4 accumulators |
| p06 | Short-circuiting | Cheap symbol filter before expensive risk check |
| p07 | Slow-path removal | Bad-tick logging moved to a cold function |
| p08 | Branch reduction | Order validation: 4 ifs vs 1 error bitmask |
| p09 | Prefetching | Random order-table lookups with __builtin_prefetch |
| p10 | Signed vs unsigned | Strided index: unsigned vs int |
| p11 | float/double mixing | Price scaling with 1.0001 vs 1.0001f |
| p12 | SIMD (SSE2) | Element-wise add, scalar vs intrinsics |
| p13 | Lock-free vs mutex | Two threads updating a fill counter |
| p14 | Disruptor-style SPSC ring | 1M messages: mutex+std::queue vs lock-free ring |

## Run (Windows PowerShell or Linux)

```powershell
cd patterns
python run_patterns.py          # all 14, writes results.md
python run_patterns.py p09 p14  # only some
```
Flags: `g++ -O2 -std=c++20 -pthread`. Run on mains power with other apps closed; timings vary run to run.

## Results in Claude's Linux sandbox (4 vCPU, g++ 13.3)
See `results_linux_sandbox.md`. Re-run on your laptop for the numbers you present.

Honest notes (good Q&A material):
- p02's large gain is partly because typed batches let the compiler vectorise, not only because the vtable is gone.
- p07 and p10 are small effects and land within noise on some runs (0.9x to 2.5x for p07, about 1.0x for p10). The paper's own signed/unsigned gain was also tiny.
- The first version of p09 (no work per lookup) was **0.79x, slower with prefetching**. It only paid off once there was real work per element. That's exactly why HotPath benchmarks every AI suggestion instead of trusting it.

## How HotPath uses this
- `catalog.json`: the approved list of pattern ids (Day 3 harness) the AI must choose from.
- `knowledge/*.md`: one note per pattern, indexed by ChromaDB for citations (Day 4 RAG).
- `patterns/pNN_*.cpp`: reference before/after pairs, also used as eval cases (Day 2) and demo inputs.
