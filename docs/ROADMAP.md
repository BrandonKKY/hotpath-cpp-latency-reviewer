# HotPath roadmap: from capstone to a tool for real quant-dev work

The capstone version reviews one function with a fixed signature against a 30-pattern catalog,
using a local model. This is what a version usable on the job would add, in priority order.

| # | Feature | Why it matters on the job |
|---|---|---|
| 1 | **Static-analysis pre-pass** (clang-tidy `performance-*` checks) before the LLM | Deterministic, never hallucinates, catches the common copy/allocation cases; the LLM then handles what rules can't express |
| 2 | **Per-pattern keyword gate** (each catalog entry lists code it needs, e.g. `missing_reserve` needs `push_back`) | Cuts false positives: a 7B model sometimes picks an id whose code isn't there |
| 3 | **Evals with precision and recall per pattern** | "Covers many cases" is recall; "usable" is precision. Measure both on a labelled snippet set, per model |
| 4 | **Any function signature** via generated Google Benchmark fixtures | Real code isn't `uint64_t run(const std::vector<uint64_t>&)` |
| 5 | **p50 / p99 / max** instead of median only | Trading cares about tail latency; median hides allocation and page-fault spikes |
| 6 | **Differential testing with edge cases** (empty, max values, duplicates, sorted, adversarial), not just random input | Random input misses the cases where a rewrite is wrong |
| 7 | **Hardware counters** (`perf stat`: cache misses, branch misses) on Linux/WSL | Evidence for *why* a rewrite is faster, not just that it is |
| 8 | **Assembly diff** (Compiler Explorer style) | Proves claims like "now vectorised" or "now inlined" |
| 9 | **Realistic input** (replayed market data) | Branch-prediction wins on random data can vanish on real feeds |
| 10 | **Diff / PR review mode** and an **MCP server** for the IDE | Fits the normal review workflow instead of copy-paste |
| 11 | **Linux + gcc/clang toolchains**, pinned cores, repeated runs | Matches production; laptop timings are noisy |
| 12 | **One message for refused and missing include paths** (/code-review #4, deferred 16 Dec until after the MVP) | Today "isn't a standard header" vs g++'s "No such file" tells a page user whether a path exists on the machine; only matters once the page is reachable by others |

**Rule for using it at work:** firm code only goes into the tool with the firm's approval, and only
with a local model (Ollama), so no code leaves the machine.
| 13 | **Sandbox for running snippets** (Docker `--network none --read-only`, or a Windows Job Object + restricted token) | Step 7 runs untrusted code natively behind an import allow-list; inline-asm syscalls, intrinsics and FILE-struct pokes can still get past it (reviewer agent, 16 Dec) |
