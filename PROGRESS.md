# Progress
Status: Tier 1 done (steps 1-6). The page reviews C++ and shows whether the original and the rewrite compile with g++; rewrites are not yet run or checked for equal output.

## Milestones (from context/HotPath_Build_Plan.md, Tier 1)
- [x] 1 (a6e6966, pushed 16 Dec) Repo + .gitignore + .env.example + first commit + first push (done-check: `git ls-files` lists .env.example, not .env; `git ls-remote --heads origin` shows main)
- [x] 2 (fa69b6f; written by Claude at Brandon's request) providers.py: ollama_ask (OLLAMA_HOST/OLLAMA_MODEL from .env) + fake_ask + ProviderError; gemini_ask/with_backup moved to step 9 (done-check: `python providers.py` answers; bad OLLAMA_HOST -> "isn't running" message, bad OLLAMA_MODEL -> "ollama pull" message, no traceback; fake_ask JSON parses)
- [x] 3 (837f7bb; written by Claude at Brandon's request) prompts.py SYSTEM_PROMPT (ICCO) + schema.py validation + reviewer.py 1 retry + examples/ (done-check: pytest 8 passed; map_orderbook 3 findings, stringstream_parser 1 finding, non-C++ -> not_cpp)
- [x] 4 (bbf6b87; written by Claude at Brandon's request) catalog.json 14 -> 30 patterns with category + source, knowledge/15-30, ids enforced by schema enum + validation, evidence field + grounding check, docs/ROADMAP.md; review fixes: clear exit on broken catalog, grounding (min 6 chars, strips "NN |", multi-line), num_ctx 16384 + too-long-code guard (done-check: `python -m pytest -q tests` 18 passed; map_orderbook -> node_container + heap_alloc_in_loop; stringstream_parser -> text_parsing + string_building; non-C++ -> not_cpp)
- [x] 5 (5065a2f; written by Claude in 3 pieces, Brandon approved) app.py Gradio over review_code: code box, 2 demo buttons, Review -> status/message, findings table, dropped findings, rewrite, model/seconds/tokens; gradio 6.33.1 on Python 3.14 review fixes 7e11a97 (dropped findings labelled) + tests for catch-all, missing demo file, build_ui; /code-review fixes aa26b34 (escape model text) + the demo-load race fix (done-check: `python -m pytest -q tests` 28 passed; `python app.py` on 127.0.0.1:7860, both demos reviewed in Chrome with Review clicked right after the demo button: map_orderbook 4 findings 22.2 s, stringstream_parser 2 findings 13.0 s; evidence/step5-*)
- [x] 6 (1cd7ec8 verify.py, 3da0113 app; written by Claude, sharpened: experiments first) compile_code + Compile section + Demo: broken code (done-check: `python -m pytest -q tests` 56 passed; `python verify.py examples/broken.cpp` matches g++ by hand, evidence/step6-verify-cli.txt; real Ollama runs evidence/step6-broken.jpg, step6-map_orderbook.jpg)
- [ ] README (7 sections) right after step 6: non-droppable

## Current task
GOAL: Tier 1 step 6. Compile the rewrite (and the pasted original) with g++ and show the result on the page.
SYMPTOM: the 7B rewrites look plausible but nothing checks them; broken code goes straight to the model and nothing reports it.
WHERE: new `verify.py` (compile_code, no UI); new `tests/test_verify.py`; new `examples/broken.cpp`; `app.py` gets one "Compile" output; `tests/test_app.py`.
CONSTRAINTS: `g++ -O2 -std=c++20 -pthread -c` (object file only, no main: linking + running is step 7); temp dir, cleaned up; timeout; g++ missing / timeout / non-zero exit -> clear message, never a traceback; temp paths shown as `snippet.cpp`; long error output trimmed; one-sentence comment per function.
DONE-CHECK: `python -m pytest -q tests` green (good code ok, broken code -> error with line number, g++ missing -> message, timeout -> message, empty rewrite -> skipped, app shows compile result); `python verify.py examples/broken.cpp` prints the g++ error.
EVIDENCE: evidence/step6-verify-cli.txt (CLI on a good and the broken snippet), evidence/step6-broken.jpg + step6-map_orderbook.jpg (real Ollama run in the page).
OUT OF SCOPE: bench/template.cpp, equivalence check, timing (step 7); retry on compile error (step 8); Docker gcc fallback (step 13).

## Decisions
- Provider change (16 Dec, Brandon): Ollama is primary (OLLAMA_MODEL from .env, default qwen2.5-coder:7b, pulled locally). Gemini (GEMINI_API_KEY) is an optional fallback. Claude API is not used. This replaces the Claude-primary decision in CLAUDE.md rule 5 and CAPSTONE_BRIEF.md §6/§9, which are now stale.
- Rubric check (16 Dec): README is a pass/fail criterion but sits in Tier 3 step 15, the "drop first" slot. Treat README + requirements.txt + slides/video as non-droppable.
- Step 3: Ollama structured output (JSON Schema in `format`), temperature 0, seed 42. In the schema, findings come before message; with message first, qwen2.5-coder:7b wrote "already efficient" and found 0 issues on both demos.
- Pytest added early (plan had it in Tier 3) because it is the done-check for the retry logic.
- Step 4 (Brandon, 16 Dec): widen the catalog to 30 job-common patterns now; other job-grade features go in docs/ROADMAP.md for after Day 10.
- Step 4: each finding quotes `evidence` before picking an id; findings whose evidence isn't on the cited line (+-1) are dropped (not retried). This fixed made-up ids (shared_ptr_copy with no shared_ptr in the code).
- Step 4 known gap (7B model): with the "declarations count" hint, map_orderbook finds node_container but also 2 weak findings (heap_alloc_in_loop quoting the `for` line; missing_reserve on a map find). Next fix is the per-pattern keyword gate (ROADMAP #2) or evals (step 12), not more prompt tuning.

- Step 5: app.py holds no review logic; run_review(code, ask_fn) returns plain values so pytest tests it with fake_ask, no browser. One last-resort `except Exception` keeps tracebacks off the page.
- Step 5 race (fixed): clicking Review milliseconds after a demo button reviewed an empty box, because the demo text came back from the server a few ms later (evidence/step5-race-before-fix.jpg). Demo buttons now set the text in the browser (`js=`, no server call); test_demo_buttons_run_in_browser_only fails on the old wiring.
- Step 5: model text (message, dropped evidence) goes through md_escape before gr.Markdown, else `std::map<double, int*>` lost its `<...>` as an HTML tag. Table cells and gr.Code are plain text already.
- Step 5 observation, the case for step 6/7: both rewrites from the 7B model look plausible but are wrong. map_orderbook's `if (price < max_levels)` is never true (prices ~100), so it returns 0; stringstream_parser's `sscanf("%s,%s")` reads the whole message into price_text. Compile + equivalence check must catch these.

- Step 6 (16 Dec, Brandon): Claude writes all code from now on, Brandon approves (CLAUDE.md rule 2 rewritten). Work "sharpened": experiment first, recommend from what was observed.
- Step 6, found by experiment on this PC (details evidence/step6-verify-cli.txt): `text=True` crashes on UTF-8 source lines g++ echoes (cp1252); `subprocess.run(timeout=)` kills g++ but not cc1plus, so a 1 s timeout took 5.9 s (now taskkill /T on the tree: 1.4 s); every #include form, #embed, `#line 2 "<file>"` and an `#ifdef __OPTIMIZE__` include could print any local file (e.g. .env) in the errors. Fix: one `g++ -E -MD` pass with the compile's own flags; refuse any linemarker or dependency outside the compiler folder.
- Step 6: compile is `-c` only (no main, no run); the original is compiled too, because the 7B model answers not_cpp for broken.cpp with no rewrite. The compile is chained with `.then` so it runs even when Ollama is down.
- Step 6 open policy choices for Brandon: do warnings (e.g. -Wreturn-type, a missing return is UB) count as a failure? How many error lines to show (now 30 lines / 4000 chars)?
- Step 6 observation: the map_orderbook rewrite compiles but is still wrong (`price < max_levels` never true, prices ~100), and the not_cpp message ("Please paste valid C++ code") is misleading for broken C++. Compiles != correct: that's step 7.
- Step 6 /code-review (16 Dec): the guard checked one g++ run and compiled in another, so `__has_include("deps.d")` leaked a file. Now one `-v -E` run writes snippet.ii, the compile reads only that, and allowed folders are g++ -v's own search list. #4 (path-exists oracle) deferred to after the MVP: docs/ROADMAP.md #12.

## Next session starts with
Tier 2 step 7: bench/template.cpp (main that builds one deterministic input, calls both run() versions, checks equal output, times median of N), compile+link+run from verify.py, "AI claimed / measured" table in the page. Reuse verify.run_gxx (tree kill, deadline) and the foreign-file check for both sources. Then README (non-droppable).
