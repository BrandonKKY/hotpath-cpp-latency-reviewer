# HotPath refinement plan (written 17 Dec 2026)

Goal: turn HotPath from a capstone prototype into (a) a tool people use to **learn** C++ latency
optimization, and (b) one Brandon could **use at work**. `docs/ROADMAP.md` lists the features;
this file puts them in order, gives each a done-check, and says why it comes where it does.

## Where we start (facts, 17 Dec)
- Works: review with the 30-pattern catalog, evidence check, compile, differential check on 5 seeded
  inputs, alternating best-median timing with noise band, 16 distinct timed inputs, Optimize loop.
- Weak: qwen2.5-coder:7b rewrites FAIL on both demos; about half its findings are weak
  (map_orderbook: 2 of 4). The 79x speed-up (evidence/slides-speedup.txt) was a hand-written fix.
- Limits: one signature `uint64_t run(const std::vector<uint64_t>&)`, median only, uniform random
  inputs, Windows MinGW g++ 16.2 at `-O2`.
- This machine: i7-14700HX, 32 GB RAM, RTX 4060 Laptop GPU (confirm VRAM with `nvidia-smi`;
  Windows reports at most 4 GB), WSL Ubuntu + Ubuntu-22.04, Docker, objdump. No clang-tidy yet.
  Ollama models: qwen2.5-coder:7b, nomic-embed-text, qwen2.5:0.5b/1.5b.

## The reframe
The checker is trustworthy and the 7B model isn't. So:
- **Learning mode:** the person writes the fix, and HotPath grades it like an online judge
  (hidden inputs, verdicts, a speed target). The model explains and gives hints instead of writing
  the final code.
- **Work mode:** deterministic checks first (static analysis, then measurement); the LLM ranks
  and explains.
Rule for every step: measure it with the evals from step 1, so no change is judged by opinion.

## Rules for each step
One step = one commit (a refactor never goes in the same commit as a feature), on a `work/<slug>`
branch. Done-check passes + run like a user + evidence in `evidence/`. Keep main demo-safe:
`python -m pytest -q tests` green before every merge.

---

## Phase 0: measure before improving (do first: everything after is scored by it)

### 1. Evals: a labelled snippet set and a scorer  (ROADMAP #3)
- `evals/snippets/*.cpp` (12-15): each with the pattern ids it really has, **including 3 clean
  snippets** (no issue), so false positives show. Reuse `patterns/` and `examples/`.
- `evals/run.py`: per model, **precision and recall per pattern**, plus the PIE-style rewrite score:
  % of rewrites that are PASS *and* faster, and mean speed-up on those.
- Done-check: `python evals/run.py --model qwen2.5-coder:7b` prints the table;
  `evidence/evals-baseline-7b.txt`. Tests use fake_ask so they stay offline.

### 2. Edge-case differential inputs  (ROADMAP #6)
- Add to the seeded random inputs: empty, size 1, all equal, sorted, reverse sorted, max values,
  many duplicates.
- Done-check: a new test where a rewrite that is wrong only on empty input → FAIL naming the input
  (`n=0`); the full suite is green; the existing examples' verdicts are unchanged.

## Phase 1: findings people can trust

### 3. Per-pattern keyword gate  (ROADMAP #2)
- Each catalog entry lists the tokens it needs (`missing_reserve` → `push_back`/`emplace_back`;
  `node_container` → `std::map`/`std::set`/`std::list`/`unordered_`; ...). A finding whose line
  (+-1) has none of them is dropped and listed as "dropped: no <token> on that line".
- Done-check: eval precision up versus step 1's baseline, recall not down more than one finding;
  map_orderbook loses the two weak findings and keeps node_container.

### 4. Static-analysis pre-pass  (ROADMAP #1)
- Install clang-tidy (WSL `apt install clang-tidy`, or a Windows LLVM build) and run its
  `performance-*` checks first; show those findings marked "clang-tidy" (deterministic). The LLM
  then only adds what clang-tidy can't see.
- Prototype first: which `performance-*` checks fire on our 30 patterns? Record that in
  `evidence/` before wiring it in.
- Done-check: eval table gets a "clang-tidy only / LLM only / both" split.

### 5. Try a stronger local model for the fix step
- Prototype: `ollama pull qwen2.5-coder:14b` (and 32b if it runs at a usable speed in 32 GB RAM).
  Run step 1's evals for each. Keep the 7B model for review if it scores the same there.
- Done-check: evals table per model, with seconds per review; a recommendation backed by the numbers.
  The choice (speed vs quality) is Brandon's.

## Phase 2: measurement a quant would accept

### 6. p50 / p99 / max per version  (ROADMAP #5)
- Record every timed call, not just the median; show p50, p99 and max for both versions.
- Done-check: test with a fake bench whose last call is 10x slower → p99/max show it, the median
  doesn't. Real run on map_orderbook saved to evidence.

### 7. Significance test instead of the fixed 1.35x noise band
- Mann-Whitney U test on the per-call times (at least 9 repetitions, as Google Benchmark's
  compare.py requires). Say "faster (p < 0.01)" / "no significant difference".
- Prototype first: replay the identical-code trials from step 7 / the code review; the U test must
  call identical code "no significant difference" in at least 95% of trials.
- Done-check: that replay in evidence; the full suite is green.

### 8. Assembly diff  (ROADMAP #8)
- `objdump -d --no-show-raw-insn` of `run` in both versions, side by side in a collapsible page
  section; a count line (instructions, calls, `call operator new`).
- Why: it teaches *why* code is faster, and proves claims like "now inlined".
- Done-check: for map_orderbook vs map_orderbook_fast, the original shows `operator new` calls
  and the fast one doesn't; saved to evidence.

## Phase 3: learning mode (the new product)

### 9. Kata set
- `katas/<id>/`: `slow.cpp`, `README.md` (the task, the speed target, hidden-input note), and a
  hint ladder (hint 1: which pattern; hint 2: the knowledge note; hint 3: a code shape), from
  `catalog.json` + `knowledge/`. Start with 5: node_container, heap_alloc_in_loop, text_parsing,
  missing_reserve, branch_reduction.
- Done-check: every kata's reference solution PASSes and meets its target (a test runs them all).

### 10. Practice tab in the page
- Pick a kata → write a fix → verdict **Accepted / Wrong answer (input named) / Too slow
  (x of target) / Compile error**, plus the speed-up and the assembly diff. "Hint" asks the
  model to explain, never to give the full code.
- Done-check: app tests via run_* functions with fake_ask; a real run per verdict type saved as
  screenshots in evidence.

### 11. Progress file
- Local `progress.json`: katas solved, best speed-up, hints used. Shown on the tab.
- Done-check: test round-trips the file; a corrupt file gives a clear message, not a crash.

## Phase 4: work mode

### 12. Linux runner in WSL  (ROADMAP #11)
- Same compile/run/time in WSL Ubuntu with gcc/clang at `-O3 -march=native` (the flags a firm
  would use), pinned to one core (`taskset`). Choose the toolchain in the page.
- Prototype first: does `perf stat` see hardware events inside WSL2 on this laptop? WSL2 often
  doesn't expose them. That answer decides step 13.
- Done-check: map_orderbook verdict + times from both toolchains in evidence.

### 13. Top-down counters  (ROADMAP #7)
- `perf stat -M TopdownL1` (Retiring / Frontend Bound / Backend Bound / Bad Speculation) before vs
  after. Only if step 12's prototype shows the counters work; else a native Linux box or skip.

### 14. Any function signature  (ROADMAP #4)
- Generate a Google Benchmark fixture (DoNotOptimize / ClobberMemory) from the function's
  declaration plus a user-supplied input generator.
- Done-check: one example per new shape (a struct by const ref, a span of doubles) PASSes.

### 15. Sandbox  (ROADMAP #13)
- Run snippets in Docker `--network none --read-only` (Docker is installed). Required before
  anyone else's code runs on a shared machine.

### 16. Realistic inputs  (ROADMAP #9)
- Replay a recorded market data file (prices/sizes) as the input instead of uniform random.

### 17. Workflow fit  (ROADMAP #10)
- Diff/PR review mode, then an MCP server so an IDE agent can call compile_and_bench.

---

## Decisions for Brandon (ask at the start of the next session, Checkpoint A)
1. Order after Phase 0: **learning mode first** (phases 1 → 3, all on Windows) or **work mode
   first** (phase 4, needs WSL)? Recommended: learning first; it reuses what works and needs no
   new platform.
2. Is the capstone graded and closed (Day 10 done)? If not, main stays frozen and everything
   stays on branches until after the demo.
3. Bigger model: OK to download qwen2.5-coder:14b (~9 GB) for step 5?

## Next session starts with
Read this file and PROGRESS.md, ask the 3 decisions above, then step 1 (evals).
