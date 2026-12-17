# HotPath study guide

This is the guide to read before the capstone Q&A. It explains what HotPath does, how each piece works, which course lesson each piece comes from, how it was built, and where it is weak. Every claim points to code (file.py:name) or to the evidence file that holds the number, and `docs/check_study_guide.py` checks those pointers (see the end).

Terms in **bold** or *italics* before section 7 are all defined in the glossary (section 7); production gap numbers are listed in section 8.

**Two branches, kept apart in this guide:**
- **`main`** is the submitted capstone (99 commits, 16-17 Dec 2026, last commit `f72eac2`). Everything marked *capstone* is there.
- **`work/production`** is later work toward "a tool a quant dev team could trust" (from `1ad297f`). Everything marked *production branch* exists only there and was not part of the submission.    

---

## 1. What HotPath does (one paragraph)

You paste a C++ function written to a fixed shape, `uint64_t run(const std::vector<uint64_t>& input)`. A local AI model (Ollama, `qwen2.5-coder:7b`) reviews it for latency problems from a fixed list of 30 patterns. Each finding must name a pattern from that list and quote the exact line it is about. The model also writes a faster rewrite.

Then HotPath **does not trust the AI**:
1. It compiles the original and the rewrite with g++.
2. It runs both on the same inputs and shows **PASS** only if every output is equal.
3. It times both and reports the measured speed-up. A speed-up within the noise band is reported as "within noise".

In **Optimize** mode, a failing rewrite goes back to the model with the harness's error message, up to 3 times. The run ends with **ACCEPT**, **STOP** or **ESCALATE**.

The one-sentence pitch: *the AI suggests, the compiler and the harness decide.*

---

## 2. How it does it: one real run, step by step

> Section 2.1 maps each step to the code; section 2.2 reads one real run's trace.

### 2.1 The pipeline

```mermaid
sequenceDiagram
    actor U as User
    participant A as app.py / agent.py
    participant R as reviewer.py
    participant P as providers.py (Ollama)
    participant S as schema.py + detectors.py
    participant V as verify.py + bench/template.cpp
    U->>A: paste C++ and click Optimize
    A->>R: review_code(code)
    R->>P: SYSTEM_PROMPT + catalog + numbered code (JSON schema, temp 0, seed 42)
    P-->>R: JSON answer
    R->>S: validate_review, is_grounded, gate_failure, detect
    S-->>R: kept / dropped findings, detector findings
    R-->>A: review + rewrite
    A->>V: best_of -> check(original, rewrite)
    V->>V: preprocess, compile, nm allow-list, objcopy, link with harness
    V->>V: run both: same inputs, compare outputs, time (best of 5 rounds)
    V-->>A: PASS/FAIL + speed-up
    alt FAIL or slower
        A->>P: FIX_SYSTEM_PROMPT + build_fix_prompt(original, rewrite, failure)
        P-->>A: new rewrite (FIX_SCHEMA)
        A->>V: check again (max 3 fixes)
    end
    A-->>U: ACCEPT / STOP / ESCALATE + trace in runs/<id>/trace.jsonl
```

| Step | What happens | Where |
|---|---|---|
| 1. Input | Empty input is refused with a message. Code too long for the context window is refused instead of being silently cut off. | `reviewer.py:review_code`, `reviewer.py:estimate_tokens` |
| 2. Prompt | The system prompt is always the same. The user message holds the 30 approved patterns (one "Spot it" hint each) and the code with line numbers. | `prompts.py:SYSTEM_PROMPT`, `prompts.py:build_review_prompt`, `prompts.py:catalog_block`, `prompts.py:number_lines` |
| 3. Model call | One HTTP POST to Ollama's `/api/chat` with a JSON Schema in `format`, `temperature` 0.0, `seed` 42 and `num_ctx` 16384. Every failure becomes a `ProviderError` with a sentence the user can act on. | `providers.py:ollama_ask`, `providers.py:ProviderError`, `providers.py:NUM_CTX` |
| 4. Validate | The answer is parsed and checked field by field: status, a line inside the code, a `pattern_id` from the catalog, an impact level, non-empty text, and an unchanged signature. If anything is wrong, the errors (not the old answer) go back to the model for one retry. | `schema.py:validate_review`, `schema.py:REVIEW_SCHEMA`, `prompts.py:RETRY_PROMPT`, `reviewer.py:MAX_TRIES` |
| 5. Ground | A finding is dropped if its quoted evidence isn't on the cited line (±1). It is also dropped if its pattern's keywords aren't there, e.g. `missing_reserve` with no `push_back` nearby. Dropped findings are still shown, labelled with why. | `schema.py:is_grounded`, `schema.py:gate_failure`, `reviewer.py:drop_reason` |
| 6. Detectors | Plain-text rules for 16 patterns add findings the model missed. They pass through the same checks and are shown as "(rule)". | `detectors.py:detect`, `reviewer.py:detector_findings` |
| 7. Includes | A rewrite that dropped a top-level `#include` of the original gets it put back. That's a packaging slip, not a wrong fix. | `schema.py:with_original_includes` |
| 8. Best of | If the review's rewrite isn't a measured win, up to 3 more are sampled (temperature 0.7, seeds 1-3). The run switches only to one that is correct **and** faster. | `agent.py:best_of`, `agent.py:sample_rewrites`, `agent.py:EXTRA_SAMPLES` |
| 9. Check | Build, run, compare, time (section 2.3). | `verify.py:check`, `verify.py:bench_in` |
| 10. Fix loop | A failure (or a measurably slower rewrite) goes back to the model, up to 3 fixes. The loop stops on: ACCEPT (a PASS that isn't slower), ESCALATE (a repeated rewrite, the same failure twice, or an unusable fix answer), or STOP (the review failed or the model is down; the review gave no rewrite; the check couldn't compare, e.g. the original doesn't compile; the fix prompt is too long; still failing after 3 fixes). | `agent.py:optimize`, `agent.py:failure_of`, `agent.py:MAX_FIXES`, `prompts.py:FIX_SYSTEM_PROMPT` |
| 11. Trace | Each step is written as one JSON line to `runs/<id>/trace.jsonl`. | `runlog.py:optimize_events`, `runlog.py:write_trace` |
| 12. Show | `app.py:run_optimize` is the Optimize button's handler: it calls `agent.py:optimize` and formats the result. The Gradio page shows the findings table, dropped findings, the rewrite, the AI's expected impact next to the measured result, and each round. | `app.py:build_ui`, `app.py:format_review`, `app.py:format_check`, `app.py:format_rounds` |

### 2.2 One real run, read from its trace

Run `runs/20261217-160955-420ea0/trace.jsonl`: a snippet pasted into the page on 17 Dec, 16:09, with several problems seeded on purpose (a map rebuilt per call, `new` per element, string building, a duplicate lookup). Each JSON line in the trace is one step:

| Trace line | What it says | What produced it |
|---|---|---|
| `input` | The pasted code | `runlog.py:optimize_events` |
| `review` | `qwen2.5-coder:7b`, 1 attempt (the first answer was valid), status `ok`. 4 model findings: `heap_alloc_in_loop` on lines 15 and 20, `string_building` on 23, `branch_reduction` on 36. 2 detector findings the model missed: `hash_map_misuse` on 15 (no `reserve`), `heap_alloc_in_loop` on 23. 1 **dropped**: `hash_map_misuse` on 26, "its quoted evidence isn't on that line" | `reviewer.py:review_code`, `schema.py:is_grounded`, `reviewer.py:detector_findings` |
| `sample` 1 | The review's own rewrite wasn't a measured win, so 3 more were sampled. Sample 1: PASS, 2.49x | `agent.py:best_of`, `agent.py:sample_rewrites` |
| `check` round 1 | "sampled rewrite 1 of 3 (the review's own wasn't correct and faster)", PASS 2.49x, no failure | `agent.py:optimize` |
| `decision` | ACCEPT, 97.68 s, 9904 tokens in and 3392 out (review + samples) | `agent.py:optimize` |

How to read it in the Q&A: the AI's own rewrite didn't win, a sampled one did, and the **harness** decided which was kept, not the model. The grounding check removed one finding whose quote was on the wrong line, and the detectors added two the model missed.

What the trace doesn't show: why the review's own rewrite lost (`best_of` keeps only the winner's result, see 6.6), and which prompt or model digest made it (production gap 5).

**The demo snippet, run fresh** (`runs/20261217-170359-95a82c/trace.jsonl`, 17 Dec 17:03, output in `evidence/gap2-demo-optimize.txt`): `python agent.py examples/map_orderbook.cpp`.

| Trace line | What it says |
|---|---|
| `review` | 1 model finding (`node_container`, line 9) + 1 detector finding (`heap_alloc_in_loop`, line 15). Two model findings dropped by the keyword gate: `heap_alloc_in_loop` on line 10 (no `new`/`malloc` there) and `missing_reserve` on line 14 |
| `sample` 1-3 | All FAIL, each differently: wrong output on n=1 (39 vs 0); a crash on n=1000 (access violation); wrong output on n=1000 (1041 vs 50342) |
| `check` round 1 | The review's own rewrite: FAIL on n=1 (original 39, rewrite 0) |
| `check` round 2 | Fix 1 sends back the same failing code |
| `decision` | ESCALATE, "The model sent back a rewrite it had already tried", 90.26 s |

How to say it in the Q&A: the 7B model wrote four plausible rewrites and **every one was wrong**. Without the harness, any of them could have been shipped. HotPath caught all four, named the input where each broke, and handed the case to a person instead of accepting it. This is the same ESCALATE result as `evidence/step8-agent-cli.txt`; other runs have ended with ACCEPT (6.4).

### 2.3 Inside `verify.check`: how a rewrite is judged

This is the part to know best, because it is where "don't trust the AI" becomes code.

1. **Only standard headers.** `g++ -E` preprocesses the snippet. Every file it pulled in (from the `-MD` dependency list and from the `# line "file"` markers) must sit inside g++'s own header folders, otherwise the snippet is refused. Then only the checked `.ii` text is compiled. (`verify.py:preprocess`, `verify.py:build_object`, `verify.py:search_dirs`)
2. **Only computation.** `nm -C -u` lists the outside functions the object calls. Anything not on an allow-list (files, shell, environment, threads) is refused before it runs. (`verify.py:forbidden_imports`, `verify.py:is_allowed`, `verify.py:ALLOWED_C`, `verify.py:DENIED_STD`)
3. **Can't replace the harness.** `objcopy --keep-global-symbol=run` hides every other symbol of the snippet, so it can't define its own `freopen` or `fflush` and take over the harness. (`verify.py:link_version`)
4. **A fixed harness owns `main()`.** `bench/template.cpp` keeps a private copy of stdout for its result lines and sends whatever the snippet prints to the null device. It prints exactly START/CASE lines per input and then one TIME line. Python accepts only exactly those lines, so forged or extra output means "tampered". (`verify.py:expected_lines`, `verify.py:parse_run`)
5. **Same inputs, compared.** The *capstone* has 10 fixed inputs: n=0, n=1, n=7, n=1000, sorted, reverse-sorted, all-equal, all-max, duplicates, plus the n=65536 timing input. The first input where the outputs differ is named in the FAIL. (`verify.py:FIXED_CASES`, `verify.py:CASE_NAMES`)
6. **No faking a speed-up.** Every timed call gets its own input, all alive at once (so none share an address), and every result goes into a checksum. A rewrite that caches answers never sees a repeat. (the timing comment in `bench/template.cpp`)
7. **Timing.** Each run times 15 calls (median, p90 and max are reported over all runs). Both versions run alternately, up to 5 rounds, and the best run median of each gives the speed-up. "Faster" or "slower" is claimed only when no run of one version overlaps the other's runs, with at least 4 runs each; otherwise it is "within noise". Under 10 µs per call, no speed-up is claimed because the 100 ns clock tick makes the ratio meaningless. (`verify.py:REPS`, `verify.py:BENCH_ROUNDS`, `verify.py:separation`, `verify.py:MIN_TIMED_NS`)
8. **No secrets reach the snippet.** The compiled program runs with an environment that holds only PATH (and SystemRoot on Windows), so `.env` values never reach it. (`verify.py:bench_env`)
9. **Never crashes the page.** Timeouts kill the whole process tree (g++ starts cc1plus). Every outcome becomes a status and a message. (`verify.py:kill_tree`, `verify.py:check`)

*Production branch* additions to `check`:
- **100 generated inputs per check** in 10 value profiles, sizes 0-4096, from a new random seed each check. The seed is recorded so a failure can be reproduced. A failing input is **shrunk** to its smallest failing prefix. (`verify.py:GEN_CASES`, `verify.py:GEN_PROFILES`, `verify.py:shrink`, `bench/template.cpp` `gen_input`)
- **ASan + UBSan stage.** MinGW has no sanitizer runtime, so `verify.py` re-runs itself under Linux g++ in WSL with `-fsanitize=address,undefined`. Every header and call check is repeated on the Linux build. A rewrite with a sanitizer report FAILs, even when its output matched. (`verify.py:sanitize`, `verify.py:sanitize_here`, `verify.py:sanitize_verdict`, `verify.py:SANITIZE_CXX_FLAGS`)

---

## 3. The course requirements, mapped to the code (traceability)

Source: `context/AI_Training_Capstone_Requirements_Dec_2026.pdf`, section 3 (requirements), section 6 (assessment) and section 9 (checklist).

| Requirement (PDF) | Where HotPath meets it | Proof |
|---|---|---|
| 3.1.1 Integrate an AI API or local model | Ollama over HTTP | `providers.py:ollama_ask`; real runs in `evidence/step8-agent-cli.txt` |
| 3.1.2 Accept user input, return a meaningful AI response | Code box + Review/Optimize in the page; CLI too | `app.py:build_ui`, `app.py:run_review`; `evidence/step5-handler.txt` |
| 3.1.3 Specific purpose (not a general chatbot) | Only C++ latency review against 30 patterns; non-C++ input gets `status: not_cpp` | `prompts.py:SYSTEM_PROMPT` constraint 1, `schema.py:STATUSES` |
| 3.1.4 Designed system prompt in a named variable | `SYSTEM_PROMPT` at the top of `prompts.py`, in ICCO sections | `prompts.py:SYSTEM_PROMPT` |
| 3.1.5 Handle errors, never crash | Every model failure is a `ProviderError` with an action ("Start it with `ollama serve`"); `check()` and `compile_code()` never raise | `providers.py:ollama_ask`, `verify.py:check`, `verify.py:compile_code`; the page keeps working when the provider fails (`tests/test_app.py`); real runs against a dead host, a bad URL and a missing model: `evidence/study-guide-provider-errors.txt`; each `requests` error's message is unit-tested with a fake `requests.post` (`tests/test_providers.py`) |
| 3.1.6 Runs cleanly from the README | 7-section README, checked by a test; fresh-clone run recorded | `tests/test_readme.py`; `evidence/readme-clean-run.txt` |
| 3.2 Python 3.10+ | README: tested on 3.14 | `README.md` Technology Stack |
| 3.2 Keys out of source, `.env` + dotenv | No key is needed (local model); settings come from `.env`; `.env` is in `.gitignore` since the first commit | `.gitignore`, `.env.example`, `providers.py:OLLAMA_HOST` |
| 3.2 Dependency file | `requirements.txt` (requests, python-dotenv, pytest, gradio, hypothesis, mcp) | `requirements.txt` |
| 3.2 One-sentence comment per function | Every function has a one-line docstring | any module, e.g. `verify.py` |
| 3.2 System prompt as a named constant at the top of the file | Yes | `prompts.py:SYSTEM_PROMPT` |
| 3.3 Repo: README, .env.example, deps, all source | Present | repo root |
| 3.3 Commit history over time | 99 commits on `main`, one change each | `git log main` |
| 3.4 Live demo with two inputs | Demo buttons: map order book, stringstream parser, broken code | `examples/`, `app.py:load_example` |
| 3.4 Q&A: system prompt, error handling, one design decision | Sections 5 and 7 of this guide | — |
| 6 Minimum: explain what the system prompt does and why | Section 5.1 of this guide | — |

**What the course mapped but the code does not have** (be ready to say so plainly):

| Planned in `context/HotPath_Build_Plan.md` | Status | Why |
|---|---|---|
| Claude API as primary, Groq option, `with_backup()` fallback (Day 1) | Not built: Ollama only | Brandon switched to Ollama as the only provider (see `CLAUDE.md` rule 5). The Gemini fallback in `.env.example` is marked "planned, not built". |
| RAG over `knowledge/` with ChromaDB (Day 4) | **Not built, by measurement** | Loop round R9: even perfect retrieval (the right note pasted in) would add at most 2 findings over the detectors, and it cost precision on the 6-snippet capstone held-out set (100% to 67%, model-only findings). `docs/IMPROVE_LOOP.md` R9, `evidence/loop-9-oracle-notes.txt` |
| Follow-up chat memory, `/explain` (Day 3) | Not built | The MCP tool `lookup_pattern` returns the catalog entry + note instead |
| Docker, Jenkins, governance doc (Day 6) | Not built | Time; the pytest suite is the verification. The *production branch* plans CI (gap 7). |
| MCP approval gate + audit log (Day 7) | Not built | The MCP server exposes only the two tools |
| Claude vs local model comparison (Day 5) | Not run | The 14B comparison was stopped for low memory (`docs/IMPROVE_LOOP.md`, "14B comparison") |

---

## 4. How the course was applied, lesson by lesson

| Day | Lesson | What it became in HotPath | Code |
|---|---|---|---|
| 1 | Calling an AI API: messages, temperature, max tokens, finish reason, token counts; a layered app; a fake provider for tests | One provider function returning one dict (`answer`, `finish`, `model`, `tokens_in`, `tokens_out`). Layers: page (`app.py`), service (`reviewer.py`), provider (`providers.py`). `fake_ask` has the same inputs and outputs, so no test calls the model. | `providers.py:ollama_ask`, `providers.py:fake_ask`, `reviewer.py:review_code` |
| 1-2 | Structured output and check-and-retry | Ollama's JSON Schema output (the catalog ids are an `enum`, so the model can't produce an unknown id), checked again in Python, with one retry that sends the errors back | `schema.py:REVIEW_SCHEMA`, `schema.py:validate_review`, `prompts.py:RETRY_PROMPT` |
| 2 | ICCO prompt design, guardrails | `SYSTEM_PROMPT` in Instruction / Context / Constraints / Output. Guardrails: C++ only (`not_cpp`), never invent numbers ("the harness measures that"), keep the signature, no UB or threads | `prompts.py:SYSTEM_PROMPT` |
| 2 | Evals | Labelled snippets scored for precision/recall per pattern and for rewrites (PASS, PASS-and-faster) | `evals/run.py:score_findings`, `evals/run.py:format_report`, `evals/labels.json` |
| 3 | Harness engineering: approved lists, validation, "not done until checks pass" | The 30-pattern catalog is the approved list. Every finding must quote its line (grounding) and pass its pattern's keyword gate. A rewrite is "done" only when the harness says PASS. | `catalog.json`, `schema.py:is_grounded`, `schema.py:gate_failure`, `verify.py:check` |
| 4 | RAG | Measured and rejected (section 3). The 30 knowledge notes are served by the MCP tool instead. | `knowledge/`, `mcp_server.py:lookup_pattern` |
| 5 | Local AI with Ollama, model size vs RAM | The only provider; `num_ctx` raised because Ollama's default window silently cuts long prompts; `seed` for repeatable demos | `providers.py:NUM_CTX`, `providers.py:ollama_ask` |
| 6 | AI review and verification: never trust AI output, test it | The whole compile, compare and time pipeline; pytest with Hypothesis; `/code-review` passes after each step, logged | `verify.py:check`, `tests/`, `CORRECTIONS.md` |
| 7 | MCP tool apps | An MCP server over stdio with `compile_and_bench` and `lookup_pattern`, tested with a real MCP client session | `mcp_server.py:compile_and_bench`, `mcp_server.py:lookup_pattern`, `tests/test_mcp_server.py` |
| 8 | Agentic loops: verify, feed evidence back, bounded repair, explicit stop | Optimize: at most 3 fixes, each fed the harness's exact failure; ACCEPT / STOP / ESCALATE with a reason; a trace per run | `agent.py:optimize`, `runlog.py:write_trace` |

**Domain source (not a course lesson):** the first 14 catalog patterns come from Bilokon & Gunduz (2023), *C++ Design Patterns for Low-latency Applications Including High-frequency Trading* (arXiv:2309.04259). The other 16 are common hot-path problems (allocation, containers, strings, logging, exceptions, division, ...). See `context/CAPSTONE_BRIEF.md` section 4.

---

## 5. Design decisions (with the alternative and what settled it)

### 5.1 The system prompt (`prompts.py:SYSTEM_PROMPT`): what each part is for

- **INSTRUCTION:** "senior low-latency C++ reviewer", three jobs: review, find hot-path problems, return a faster rewrite. A narrow role keeps the answer on topic.
- **CONTEXT:** who the users are (juniors moving into trading, so explain the pattern, not only the fix). It also tells the model about the **harness**: its rewrite will be compiled with `-O2` and compared on the same inputs. A model that knows it will be tested is told why exactness matters.
- **CONSTRAINTS:**
  1. C++ only, otherwise `not_cpp` with a message. This is the guardrail.
  2. Use only approved pattern ids, quote the line, and check declarations too (a container choice is often the problem itself).
  3. **Never invent numbers.** The harness measures speed, and the model gives only high / medium / low.
  4. Same signature, same output, every header included.
  5. No UB, intrinsics or threads. The harness can't check threaded code, and UB "passes" by luck.
- **OUTPUT:** one JSON object; `message` written last, so the summary comes after the findings.

**Why the catalog and the code are in the user message, not the system prompt:** the system prompt stays constant, while the catalog block and the numbered code are data. The line numbers exist so the model can cite lines accurately, and grounding then checks those citations.

### 5.2 Decision log

| Decision | Alternative | What settled it | Commit / evidence |
|---|---|---|---|
| One fixed signature `uint64_t run(const std::vector<uint64_t>&)` | Any function | It makes compile + compare + time automatic: the AI rewrites only the body | `context/HotPath_Build_Plan.md` section 2 |
| JSON Schema output **and** Python validation | Trust the schema alone | The schema constrains shape; Python also checks things a schema can't: line in range, signature unchanged | `837f7bb`, `bbf6b87` |
| Evidence grounding (quote must be on the cited line ±1) | Accept the model's line numbers | The 7B model cites lines that don't hold the code; dropped findings are shown, not hidden | `schema.py:is_grounded` |
| Per-pattern keyword gate | No gate | Tuning precision 41.7% to 62.5%, recall unchanged | `7fb4ce1`; `evidence/evals-baseline-7b.txt` (before), `evidence/evals-7b-keyword-gate.txt` (after) |
| Put back dropped `#include`s | Count them as FAIL | PASS-and-faster 4 to 6 of 12 | `e1293e5`; `evidence/evals-7b-includes.txt` |
| Deterministic detectors for 11 patterns | Model only | Tuning precision 62.5% to 81.2%, recall 33.3% to 86.7% (but see 6.1: the rules were written knowing those snippets) | `4a0c4d5`; `docs/IMPROVE_LOOP.md` R5 |
| Header table for missing headers | Keep it | **Reverted**: no metric moved | `docs/IMPROVE_LOOP.md` R3 |
| Yes/no "second look" by the model | Keep it | **Reverted**: no change, twice as slow, and the verdict flipped with prompt wording | `docs/IMPROVE_LOOP.md` R6 |
| Best of up to 4 rewrites | One rewrite | Held-out PASS 60% to 80%. Corrected later: switch only to a sample that is correct **and** faster | `12e4c51`, `6f6ed35`; `docs/IMPROVE_LOOP.md` R7 |
| No RAG | Build ChromaDB RAG | Oracle-note experiment: at most 2 more findings, worse held-out precision | `docs/IMPROVE_LOOP.md` R9 |
| Noise band of 1.35 (capstone) | No band, or a statistical test | Identical code measured up to 1.31x apart in 30 trials, so NOISE_BAND = 1.35 (`evidence/step7-bench-cli.txt`). | `a5edb6c` |
| Run separation (gap 3) replaces the band | A wider fixed band (1.75x) | A/A on the 39 timeable eval snippets: identical code up to 2.56x apart; false claims 4.6% with band 1.35x, 2.1% with band 1.75x, 1.0% with separation, which also caught every real speed-up the band caught (`evidence/gap3-rules.txt`). | `verify.py:separation`; `bench/aa_noise.py` |
| Every timed call gets its own input | One input reused | A rewrite could cache the answer and fake a speed-up | `ad58290` |
| Ollama only (local) | Claude API primary | Brandon's choice: free, offline, no code leaves the machine | `CLAUDE.md` rule 5 |
| *Production:* lockbox set, opened once | Re-use held-out | The 6 held-out snippets had fed the keep rule for 10 rounds, so they were no longer blind | `1ad297f`, `8a41821` |
| *Production:* ASan/UBSan in WSL | MinGW only | MinGW has no `-lasan`; a same-output rewrite that reads past the end PASSed before | `e2ad282`; `tests/test_sanitize.py` |

---

## 6. Limits and failure modes (with the numbers)

### 6.1 Finding quality is lower on unseen code
The capstone loop reached tuning precision 81.2% and recall 86.7% (`docs/IMPROVE_LOOP.md`, end of loop). On the *production branch*, 21 new snippets were labelled blind before any model saw them. Measured with Wilson intervals:

| Set | Precision [95% Wilson interval] | Recall [95% Wilson interval] | Source |
|---|---|---|---|
| tuning (15) | 81.2% [57-93] | 86.7% [62-96] | `evidence/gap1-baseline-tuning.txt` |
| held-out (27 = the 6 capstone ones + 21 new) | 66.7% [44-84] | 57.1% [37-76] | `evidence/gap1-baseline-heldout.txt` |
| held-out, after gap 8's 5 new detectors | 70.0% [48-85] | 66.7% [45-83] | `evidence/gap8-heldout.txt` |

Recall falls about 30 points on code nobody tuned on. Gap 8 recovered some of it, but its detectors were kept by their held-out score, so from then on held-out is a validation set, not a blind one; only the sealed lockbox still gives a blind number. The detectors were written knowing the tuning snippets, so the tuning number overstates what a new user would see. The intervals are wide because the sets are small.

### 6.2 The 7B model's rewrites are often wrong
Held-out rewrites: PASS 73.7%, PASS-and-faster 36.8% (`evidence/gap1-baseline-heldout.txt`). In Optimize, the model often resends the same wrong fix, so the run ESCALATEs (`evidence/step8-agent-cli.txt`).

### 6.3 Timing is noisy on a laptop
The same hand-written order-book fix measured 56.16x (`evidence/loop-4-edge-inputs.txt`), 60.04x (`README.md`) and 79.43x (`evidence/slides-speedup.txt`) on different runs. Quote the order-book speed-up as a range across runs, never as a precise number.

### 6.4 The demo isn't fully reproducible
Even at temperature 0 with a fixed seed, map_orderbook gave ACCEPT 56x in one run and ESCALATE in another (`docs/IMPROVE_LOOP.md`, R8). The likely cause is GPU nondeterminism. Keep the backup recording.

### 6.5 Scope and safety
- One function shape only. Threaded code is refused (`std::thread` is on the deny-list), so concurrency patterns can be reviewed but their rewrites can't be checked.
- Snippets run natively, not sandboxed. The allow-list blocks files, the shell, the environment and threads, but inline assembly could get past it (`README.md` Known Limitations 3).
- *Production branch:* the sanitizer stage needs WSL; without it the message says "Sanitizers not run".

### 6.6 The trace leaves things out
`runlog.py:optimize_events` records the sampled rewrites and the rounds. When a sample wins, the check of the review's own rewrite is replaced by the winner's in `agent.py:best_of`, so the trace can't say why the model's first answer lost. The trace also doesn't yet record the model digest, a prompt hash or the g++ version (production gap 5).

---

## 7. Glossary

### 7.1 AI and course terms

| Term | Meaning, on this project's code |
|---|---|
| System prompt | The fixed instructions sent with every request: `prompts.py:SYSTEM_PROMPT` |
| ICCO | Instruction, Context, Constraints, Output: the four sections of the system prompt |
| Structured output | Ollama's `format` field holds a JSON Schema, so the reply must be JSON of that shape (`schema.py:REVIEW_SCHEMA`) |
| Enum | The list of allowed values for `pattern_id` in the schema: the 30 catalog ids |
| Check-and-retry | Validate the answer; on errors, send the errors back once (`reviewer.py:MAX_TRIES` = 2 tries) |
| Temperature | Randomness of sampling. 0.0 for reviews and fixes (repeatable), 0.7 for the extra samples (variety) (`agent.py:SAMPLE_TEMPERATURE`) |
| Seed | Fixes the random choices, so the same prompt gives the same answer. Reviews and fixes pass no seed, so they use `providers.py:ollama_ask`'s default of 42; the extra samples use seeds 1-3 |
| Context window (`num_ctx`) | How many tokens the model sees. Ollama's default silently cuts long prompts, so HotPath sets 16384 and refuses code that won't fit (`providers.py:NUM_CTX`) |
| Token | A piece of text the model counts; HotPath estimates 3 characters per token (`reviewer.py:CHARS_PER_TOKEN`) |
| Finish reason | Why the model stopped; `length` means it was cut off, and the retry says so |
| Guardrail | A rule that keeps the model on task: C++ only, no invented numbers |
| Hallucination | The model stating something that isn't true, e.g. citing a line without that code. Grounding drops those findings. |
| Grounding | Checking that a finding's quoted evidence is really on its line (`schema.py:is_grounded`) |
| Keyword gate | A per-pattern check that the code tokens a pattern needs are near the cited line (`schema.py:gate_failure`, `catalog.json` `gate`) |
| Approved list / catalog | The 30 allowed pattern ids with hints (`catalog.json`, loaded by `schema.py:load_catalog`) |
| Fake provider | A stand-in model for tests with the same interface (`providers.py:fake_ask`) |
| Layered architecture | UI → service → provider; each layer can be tested alone |
| Eval | Scoring the system on labelled examples (`evals/run.py`) |
| TP / FP / FN | True positive (right pattern on the right line ±1), false positive (wrong pattern or line), false negative (a labelled issue nobody found) (`evals/run.py:score_findings`) |
| Precision | TP / (TP + FP): of the findings shown, how many are right |
| Recall | TP / (TP + FN): of the real issues, how many were found |
| Tuning / held-out set | Snippets used to improve the system vs snippets kept back to confirm a change didn't overfit |
| Overfitting | Getting better on the examples you tuned on but not on new ones (6.1 shows it happened) |
| RAG | Retrieval-augmented generation: fetch relevant notes and add them to the prompt. Measured and not built (R9) |
| Oracle experiment | Testing the best case (perfect retrieval) before building something, to see if it can help at all |
| Agentic loop | The model acts, a checker verifies, and the evidence is fed back, with a bound and an explicit stop reason (`agent.py:optimize`) |
| ACCEPT / STOP / ESCALATE | Loop outcomes: done; can't continue (not the model's fault, or out of tries); a person should look (no progress) |
| Best-of-N | Sample several answers and let a checker pick (`agent.py:best_of`) |
| Run trace | A JSON-lines log of every step of a run (`runlog.py`) |
| MCP | Model Context Protocol: a standard way for an AI client to call tools. HotPath's server exposes `compile_and_bench` and `lookup_pattern` |
| *Production:* Lockbox | A test set opened only once, at the very end, locked by a sha256 hash (`evals/run.py:lockbox_problem`, `evals/lockbox/LOCK`) |
| *Production:* Wilson interval | A 95% confidence interval for a proportion that works at small n (`evals/run.py:wilson`) |
| *Production:* Bootstrap by snippet | Resample whole snippets to get an interval, since findings in one snippet aren't independent (`evals/run.py:bootstrap_by_snippet`) |
| *Production:* McNemar test | A paired test that counts only items that changed between two runs (`evals/compare.py:mcnemar_p`) |

### 7.2 Verification and C++ tool terms

| Term | Meaning, on this project's code |
|---|---|
| Harness | The fixed C++ `main()` that calls `run()` and prints results: `bench/template.cpp` |
| Differential testing | Run two implementations on the same inputs and compare: original vs rewrite in `verify.py:bench_in` |
| Equivalence (here) | Same output on every tested input. It is a test, not a proof. |
| Edge cases | Inputs random data rarely hits: empty, one element, sorted, all-equal, all-max, duplicates |
| *Production:* Property-based testing | Generate many varied inputs instead of a few fixed ones (`verify.py:GEN_CASES`) |
| *Production:* Shrinking | Reduce a failing input to the smallest one that still fails (`verify.py:shrink`) |
| Median of N | The middle timing of N calls; robust to one slow outlier (`patterns/bench.hpp` `median_ns`) |
| Noise band | The ratio range treated as "no real difference". The capstone used a fixed 1.35x; gap 3 replaced it with run separation (`verify.py:separation`) |
| `do_not_optimize` | Stops the compiler from deleting the call whose result isn't otherwise used (`patterns/bench.hpp`) |
| `-O2` | The g++ optimisation level both versions are built with (`verify.py:CXX_FLAGS`) |
| Preprocess (`-E`) | Expand `#include` and macros; HotPath checks which files it pulled in |
| `nm -u` | Lists the undefined (outside) symbols an object file calls; the allow-list reads it |
| `objcopy --keep-global-symbol` | Makes every symbol except `run` local, so the snippet can't replace harness functions |
| Allow-list | The outside calls a snippet may make (`verify.py:ALLOWED_PREFIXES`, `verify.py:ALLOWED_C`, `verify.py:ALLOWED_RE`) |
| Tampered | Output lines that aren't exactly what the harness prints, e.g. the snippet printed before `main()` |
| *Production:* ASan / UBSan | AddressSanitizer (bad memory access) and UndefinedBehaviorSanitizer (e.g. signed overflow), built into the program by `-fsanitize=address,undefined` |
| *Production:* WSL | Windows Subsystem for Linux; runs the Linux g++ that has the sanitizer runtimes |
| *Production:* Weak symbol / COMDAT | Template code both object files contain; the linker keeps one copy. Why `verify.py:shared_weak_symbols` exists |
| UB (undefined behaviour) | Code the C++ standard gives no meaning to (signed overflow, out-of-bounds read). It may happen to give the "right" answer. |

### 7.3 The 30 latency patterns (generated from `catalog.json`)

"Detector": `detectors.py` has a fixed rule for it. "Gate": a keyword gate checks the model's findings for it. "Eval snippets": tuning or held-out snippets labelled with it (lockbox not listed).

| # | Pattern id | Name | Category | The problem (catalog) | The fix (catalog) | Detector | Gate | Eval snippets |
|---|---|---|---|---|---|---|---|---|
| 1 | `cache_warming` | Cache warming | memory | Data the hot path needs has gone cold in cache after idle time, so the first events after a quiet period pay for cache misses. | Touch (read) the tables and objects the hot path uses during idle time or on a timer, so they stay resident in cache when the next order arrives. | - | - | - |
| 2 | `compile_time_dispatch` | Compile-time dispatch (templates/CRTP instead of virtual) | dispatch | Virtual calls go through a vtable pointer, can't be inlined, and mixed object types in one loop defeat branch prediction and vectorisation. | Make the concrete type known at compile time with templates or CRTP, and process objects in batches of one type so calls are inlined. | - | - | `p04_virtual_pricer` |
| 3 | `constexpr` | constexpr / compile-time computation | compiler | Values that depend only on constants (tables, scale factors, masks) are recomputed at runtime on every call. | Compute them with constexpr functions or tables so the compiler bakes the results into the binary. | - | - | - |
| 4 | `inlining` | Inlining small hot functions | compiler | Calling a tiny function in a tight loop costs a call/return and hides the body from the optimiser. | Keep small hot helpers visible in headers and mark them inline; use always_inline sparingly for proven hot spots. | - | - | `p31_noinline_fee` |
| 5 | `loop_unrolling` | Loop unrolling with independent accumulators | compiler | A reduction like `s += x[i]` on doubles is a serial dependency chain: each add waits for the previous one (the compiler can't reorder FP adds without -ffast-math). | Unroll by 4 or 8 with separate partial sums, then combine them at the end. | - | - | - |
| 6 | `short_circuit` | Short-circuit ordering | control_flow | In `a && b`, if the expensive check comes first it runs on every message even when the cheap check would have rejected it. | Order conditions so the cheapest and most likely to fail is first. | - | - | - |
| 7 | `slowpath_removal` | Slow-path removal (cold error handling) | control_flow | Rare error-handling code (logging, string formatting, exceptions) sits inline in the hot loop, bloating it and polluting the instruction cache. | Move rare-case code into a separate noinline/[[gnu::cold]] function and mark the branch unlikely ([[unlikely]] or __builtin_expect). | - | - | - |
| 8 | `branch_reduction` | Branch reduction (error bitmask) | control_flow | Several unpredictable if-checks on random data cause branch mispredictions (~15-20 cycles each). | Compute all conditions as 0/1 values, OR them into one error mask, and test it once (or add it arithmetically). | - | - | `p25_reject_branches` |
| 9 | `prefetching` | Software prefetching | memory | Random lookups into a large table miss cache; each miss stalls for ~100 ns while memory loads. | When the next addresses are known ahead of time, issue __builtin_prefetch a few iterations early so loads overlap with work. | - | - | `p28_big_table_lookup` |
| 10 | `signed_vs_unsigned` | Signed vs unsigned loop indices | numeric | A 32-bit unsigned index must wrap at 2^32, which can stop the compiler widening it to a simple 64-bit pointer increment. | Use size_t or a signed int index for loop counters used in address arithmetic; avoid mixing signed and unsigned in comparisons. | - | - | `p26_u32_index` |
| 11 | `float_double_mixing` | Avoid mixing float and double | numeric | A double literal like 1.1 in float maths promotes every element to double and back, adding conversions and halving SIMD width. | Use float literals (1.1f) and float functions consistently, or use double everywhere. | - | - | `p01_float_vwap` |
| 12 | `simd` | SIMD vectorisation | compiler | Processing one element per instruction leaves most of the CPU's vector width unused. | Write simple, contiguous loops the compiler can auto-vectorise, or use SSE/AVX intrinsics for proven hot spots. | - | - | - |
| 13 | `lock_free_atomic` | Lock-free atomics instead of a mutex | concurrency | Taking a std::mutex for a tiny update costs lock/unlock and can block a thread if the holder is descheduled. | Use std::atomic with fetch_add / compare_exchange and the weakest memory order that is correct. | - | - | - |
| 14 | `spsc_ring_buffer` | Disruptor-style SPSC ring buffer | concurrency | A mutex-protected std::queue between threads locks on every message and allocates as it grows. | Use a pre-allocated power-of-two ring buffer with one producer and one consumer, only two atomic indices, and head/tail on separate cache lines. | - | - | `p09_mutex_queue_pipeline` |
| 15 | `heap_alloc_in_loop` | Heap allocation on the hot path | memory | new/malloc (and anything that allocates: std::string, std::vector, std::to_string, make_shared) inside a per-event loop costs an allocator call, possible locking and cache misses on every iteration, with rare very slow calls that hurt tail latency. | Allocate once up front: reuse buffers, preallocate a pool or arena, store objects by value in a contiguous container. | yes | yes | `e01_map_orderbook`, `e12_heap_alloc_scratch`, `p18_window_by_value` |
| 16 | `missing_reserve` | Vector growth without reserve | memory | push_back into a vector of known or bounded size reallocates and copies the whole buffer each time capacity runs out. | Call reserve(n) once before the loop, or size the vector up front and assign by index. | yes | yes | `e03_missing_reserve`, `e12_heap_alloc_scratch`, `h06_emplace_pairs` |
| 17 | `shared_ptr_copy` | shared_ptr copies on the hot path | memory | Copying a std::shared_ptr does an atomic increment and later an atomic decrement; across threads this bounces the control block's cache line. | Pass const std::shared_ptr<T>& or a plain T& / T* when ownership isn't transferred; use unique_ptr or values when sharing isn't needed. | yes | yes | `e10_shared_ptr_copy` |
| 18 | `node_container` | Node-based container where a flat one would do | containers | std::map, std::set and std::list allocate one node per element and chase pointers on every lookup, so each step is a likely cache miss. | Use a flat layout: std::vector (sorted, binary search), a fixed array indexed by price level / id, or a flat hash map. | yes | yes | `e01_map_orderbook`, `h02_list_fifo` |
| 19 | `hash_map_misuse` | Hash map misuse | containers | std::unordered_map allocates a node per entry, rehashes when it grows, and a poor hash or double lookups (find then operator[]) add work to every access. | reserve() to the expected size, do one lookup (try_emplace / the iterator from find), use a good hash, or an open-addressing flat map. | yes | yes | `e07_hash_map_misuse`, `p03_count_then_index` |
| 20 | `aos_vs_soa` | Array-of-structs layout for column scans | containers | Looping over one field of a big struct (array of structs) loads whole cache lines of fields you don't use. | Store hot fields in their own arrays (struct of arrays), or split hot and cold fields into separate structs. | - | yes | `e11_aos_vs_soa`, `p17_order_struct_scan` |
| 21 | `copy_by_value` | Unneeded copies | copies | Passing large objects (vectors, strings, structs) by value, copying in range-for loops, or returning by copy without move duplicates memory and allocations. | Take const T& for read-only arguments, use for (const auto& x : v), and std::move when transferring ownership. | yes | - | `e04_copy_by_value`, `p18_window_by_value` |
| 22 | `text_parsing` | Slow text parsing | strings_io | std::stringstream, std::stod/stoi/atof and std::getline allocate, are locale-aware and check for errors in slow ways; parsing market data with them costs microseconds per message. | Parse with std::from_chars (no allocation, no locale) over a std::string_view, or a hand-written fixed-format parser. | yes | yes | `e02_stringstream_parser`, `h04_stoull_parse`, `p20_csv_roundtrip` |
| 23 | `string_building` | String building on the hot path | strings_io | std::to_string, operator+ concatenation and std::format/ostringstream create temporary strings and allocate on every message. | Write into a preallocated char buffer (std::to_chars), reuse one std::string with reserve, or avoid building text at all on the hot path. | yes | yes | `e02_stringstream_parser`, `h01_string_key`, `h04_stoull_parse` |
| 24 | `logging_on_hot_path` | Synchronous logging or I/O on the hot path | strings_io | std::cout, printf, std::endl (which flushes) and synchronous log calls do formatting and system calls, adding microseconds and big jitter. | Log asynchronously: push a small binary record to a lock-free queue and format it on another thread; use '\n' instead of std::endl. | - | - | - |
| 25 | `exceptions_on_hot_path` | Exceptions for control flow | control_flow | Throwing an exception is very slow (thousands of cycles: allocation plus stack unwinding); using throw/catch for expected cases like 'order rejected' puts that on the hot path. | Return error codes, std::optional or std::expected for expected failures; keep exceptions for truly exceptional cases. | yes | yes | `e08_exceptions`, `p12_throwing_validator` |
| 26 | `redundant_work_in_loop` | Redundant work inside a loop | control_flow | Work whose result doesn't change between iterations (size(), strlen, a lookup, a division by a constant, a function call the compiler can't see through) is recomputed every iteration. | Hoist loop-invariant work above the loop and keep the result in a local variable. | - | - | `e05_redundant_work` |
| 27 | `std_function_overhead` | std::function / type-erased callbacks | dispatch | std::function adds an indirect call that can't be inlined and may heap-allocate when it stores a large lambda. | Use templates or auto lambda parameters (static dispatch), a function pointer, or a small fixed-capacity callback type. | yes | yes | `e09_std_function` |
| 28 | `false_sharing` | False sharing | concurrency | Two threads write different variables that sit in the same 64-byte cache line, so the line ping-pongs between cores even though no data is shared. | Align or pad per-thread data to its own cache line, e.g. alignas(std::hardware_destructive_interference_size) or alignas(64). | - | - | `p08_adjacent_counters` |
| 29 | `syscall_on_hot_path` | System calls and clock reads on the hot path | concurrency | Calls that enter the kernel or are slow to read (system_clock::now on some systems, gettimeofday, sleep/yield, file or socket calls, mutexes that block) add microseconds and jitter. | Read time with steady_clock or the TSC once per event batch, move I/O and sleeps off the hot thread, busy-poll instead of blocking. | - | - | - |
| 30 | `expensive_division` | Division and modulo by runtime values | numeric | Integer division and % by a value unknown at compile time take tens of cycles, versus about one cycle for shifts and masks. | Make the divisor a compile-time constant, use a power of two with & (n - 1), or multiply by a precomputed reciprocal. | yes | yes | `e06_expensive_division`, `h03_ring_modulo` |

---

## 8. How it was developed

1. **16 Dec, Tier 1 (steps 1-8 on `main`):** `.env.example` and Ollama (step 1), providers + fake (2), ICCO prompt + schema + retry (3), catalog + grounding (4), Gradio page (5), compile check (6), harness + timing (7), README (8a), Optimize loop (8b). Each step was a branch (`work/step5-gradio`, `work/step6-compile`, `work/step7-bench`, ...), reviewed with `/code-review`, with fixes as separate commits.
2. **17 Dec, evals:** a 15-snippet labelled set and a scorer (`98e083a`, `481f668`), then the keyword gate and the include fix, each judged by the evals.
3. **17 Dec, improve loop (`docs/IMPROVE_LOOP.md`):** one measured change per round on `work/improve-loop`, with a keep rule: the target metric goes up and precision/recall drop by at most one finding on both sets. 10 rounds: 7 kept, 2 reverted, 1 experiment (no RAG). Then 9 `/code-review` fixes, merged to `main` (`f72eac2`).
4. **17 Dec, production branch:** 8 gaps toward "a tool a quant team could trust". Gap numbers used in this guide:
   1. Evidence: 60+ snippets, a blind lockbox, confidence intervals. **Done.** Logged as loop line P1 ("P" = production round) in `docs/IMPROVE_LOOP.md`.
   2. Correctness: generated inputs, shrinking, ASan/UBSan. **Done**; eval rerun in progress.
   3. Benchmark validity: median and p99, pinned core, a noise band measured per run.
   4. Sandbox: time and memory limits, no network, temp dir only.
   5. Reliability: cached reviews, model and prompt versions in every trace.
   6. Scope: more than one function signature.
   7. Operations: CI and a pre-commit CLI.
   8. Detectors: more than 11 patterns, each with look-alike tests.

**Working rules that show in the history:** one change per commit; a test that fails without the change (mutation-checked); evidence saved to `evidence/`; corrections logged with the check that would have caught them (`CORRECTIONS.md`).

---

## 9. Q&A practice (answer aloud, then open)

<details><summary>1. What does your system prompt do, and why is it written that way?</summary>
It makes the model a narrow low-latency C++ reviewer and tells it that a harness will compile and test its rewrite. ICCO sections keep it organised. The key constraints are: only approved pattern ids, quote the exact line, never invent speed numbers (the harness measures them), keep the signature, no UB or threads. It's a named constant at the top of `prompts.py` so it's easy to find and change. The catalog and code go in the user message because they are data, not instructions.
</details>

<details><summary>2. What happens if Ollama is down?</summary>
`ollama_ask` catches the connection error and raises `ProviderError("Ollama isn't running at ... Start it with `ollama serve`.")`. The page shows that sentence. Other cases have their own message: bad URL, timeout, model not installed (with the `ollama pull` command), an empty answer, a body that isn't JSON. The compile check still works without the model.
</details>

<details><summary>3. How do you stop the model inventing a pattern?</summary>
Three layers. The schema's `pattern_id` is an enum of the 30 ids, so Ollama can only output one of them. `validate_review` checks it again in Python. The finding must also quote code that is on its line (grounding) and contain its pattern's keywords (gate), otherwise it is dropped, and the page shows that it was.
</details>

<details><summary>4. Why one fixed function signature?</summary>
So verification is automatic: one harness can generate inputs, call `run()` on both versions, compare and time them. The AI only rewrites the body. The cost is scope: real code needs its own harness (Known Limitation 2).
</details>

<details><summary>5. How do you know the rewrite is correct?</summary>
I don't take the model's word. Both versions are built with g++ `-O2` and run on the same inputs (10 fixed, including edge cases, on `main`; plus 100 generated per check on the production branch). PASS only if every output matches. It is testing, not a proof. On the production branch, ASan/UBSan also catch bugs that give the right answer by luck.
</details>

<details><summary>6. Why not just let the model say how much faster it is?</summary>
Models invent numbers. The prompt forbids it, and the model only gives high/medium/low. The page then puts "AI expected" next to the measured result, so you can see when the AI was wrong.
</details>

<details><summary>7. How do you decide a speed-up is real?</summary>
Identical code timed against itself differs because of the OS, CPU frequency and cache. The capstone saw up to 1.31x in 30 trials and set NOISE_BAND = 1.35 (`evidence/step7-bench-cli.txt`). Gap 3 ran identical code against itself on every eval snippet: up to 2.56x apart (`e03_missing_reserve`, whose runs jump between about 130 and 330 µs), and 4.6% of trials beyond band 1.35x, so a fixed band was wrong. Now a speed-up counts only if every rewrite run beat every original run (at least 4 runs each). For identical code that happens by chance 0.8% of the time with 5 runs; measured: 1.0%. It still caught every real speed-up the old band caught (`evidence/gap3-rules.txt`).
</details>

<details><summary>8. Couldn't a rewrite cheat the benchmark?</summary>
The harness is built for it. Every timed call gets its own input, all alive at once, so caching by size, address or content never sees a repeat. All results go into a checksum that must match the original's. The snippet's own output goes to the null device, and any extra or forged line means "tampered". `objcopy` hides every snippet symbol except `run`, so it can't replace harness functions.
</details>

<details><summary>9. Is it safe to run pasted code?</summary>
Partly. Only standard headers are allowed. An allow-list on the compiled object refuses files, the shell, the environment and threads. The program gets no secrets from `.env`, and hangs are killed. It is not a sandbox: inline assembly could get past it. So: only review code you'd run yourself. A real sandbox is gap 4.
</details>

<details><summary>10. ACCEPT vs STOP vs ESCALATE?</summary>
ACCEPT: the rewrite PASSes and isn't measurably slower. STOP: the loop can't continue, either because it isn't the model's fault (original broken, model down, no rewrite) or because it is still failing after 3 fixes. ESCALATE: no progress (the same rewrite again, the same failure twice, or an unusable answer), so a person should look.
</details>

<details><summary>11. Why didn't you build RAG?</summary>
I measured first. I pasted the *correct* note into the prompt (perfect retrieval, the best RAG could do). It added at most 2 findings on the tuning set over what the detectors already found, and held-out precision dropped from 100% to 67%. Building ChromaDB for that wasn't worth it.
</details>

<details><summary>12. Why have both detectors and the model?</summary>
They fail differently. Detectors are fixed text rules: precise and repeatable, but only for 16 patterns. The model covers all 30 and explains, but misses and invents things. Detector findings go through the same grounding and gate checks, and duplicates of the model's findings are removed.
</details>

<details><summary>13. Precision 81%: is that good?</summary>
It is on the tuning set, which I improved against, so it's optimistic. On 21 new snippets labelled blind, precision was 66.7% [44-84] and recall 57.1% [37-76]. The intervals are wide because the sets are small, so the honest claim is "roughly two-thirds of findings are right on new code". Gap 8's detectors raised that set to 70.0% and 66.7%, but they were kept by that score, so the blind number now has to come from the lockbox.
</details>

<details><summary>14. Why temperature 0 and a seed?</summary>
For repeatable reviews and fixes, so the demo and the evals give the same answer each time. It isn't perfect: map_orderbook still gave ACCEPT once and ESCALATE once, probably GPU nondeterminism. The extra samples use 0.7 on purpose, to get different rewrites.
</details>

<details><summary>15. What was harder than expected?</summary>
Making the check trustworthy. The model's rewrites compiled and looked plausible but returned 0 for every input or crashed. Then the harness itself had holes: forged output, symbol overrides, cached answers. Each one was found, fixed and given a test (`175024f`, `ad58290`).
</details>

<details><summary>16. What would you do differently?</summary>
Label a blind held-out set on day one. The tuning numbers looked great, but recall on new code was about 30 points lower, which I only learned when 21 new snippets were labelled before any run.
</details>

<details><summary>17. Why Ollama and not a cloud API?</summary>
Free, offline, and no code leaves the machine, which matters for trading code. The cost is a weaker 7B model: it finds problems better than it repairs them.
</details>

<details><summary>18. How is the context window handled?</summary>
Ollama's default window silently cuts long prompts, so `num_ctx` is 16384. `review_code` estimates the tokens (3 characters each) and refuses code that wouldn't leave room for the answer and the retry, instead of reviewing half of it. The budget is `NUM_CTX - MAX_ANSWER_TOKENS - RETRY_MARGIN_TOKENS` = 16384 - 3000 - 500 = 12884 tokens for the system prompt, catalog and code together.
</details>

<details><summary>19. How do the tests run without the model?</summary>
`fake_ask` has the same inputs and output dict as `ollama_ask`, so every layer above it can be tested offline. The g++ parts use real g++. 351 tests on the production branch.
</details>

<details><summary>20. What does MCP add?</summary>
Other AI clients (Claude Desktop, MCP Inspector) can call HotPath's checker as a tool: `compile_and_bench(original, rewrite)` returns the verdict and speed-up, and `lookup_pattern(id)` returns the catalog entry and note. A test runs a real client session over stdio.
</details>

---

## 10. How this guide was checked

- `python docs/check_study_guide.py` checks three things: every file.py:name reference names a function, class or constant defined in that file; every backticked repo path exists; every percentage, speed-up ("NNx") and interval on a line that cites a file appears in that file. Output: `evidence/study-guide-check.txt`.
- A fresh agent was given only this guide and 15 of the questions above, and its answers were graded against the code. Result: `evidence/study-guide-blind-quiz.txt`.
