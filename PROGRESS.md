# Progress
Status: Tier 1 steps 1-5 done. Reviewer runs end to end in a Gradio page (python app.py); rewrites are not compiled or checked yet.

## Milestones (from context/HotPath_Build_Plan.md, Tier 1)
- [x] 1 (a6e6966, pushed 16 Dec) Repo + .gitignore + .env.example + first commit + first push (done-check: `git ls-files` lists .env.example, not .env; `git ls-remote --heads origin` shows main)
- [x] 2 (fa69b6f; written by Claude at Brandon's request) providers.py: ollama_ask (OLLAMA_HOST/OLLAMA_MODEL from .env) + fake_ask + ProviderError; gemini_ask/with_backup moved to step 9 (done-check: `python providers.py` answers; bad OLLAMA_HOST -> "isn't running" message, bad OLLAMA_MODEL -> "ollama pull" message, no traceback; fake_ask JSON parses)
- [x] 3 (837f7bb; written by Claude at Brandon's request) prompts.py SYSTEM_PROMPT (ICCO) + schema.py validation + reviewer.py 1 retry + examples/ (done-check: pytest 8 passed; map_orderbook 3 findings, stringstream_parser 1 finding, non-C++ -> not_cpp)
- [x] 4 (bbf6b87; written by Claude at Brandon's request) catalog.json 14 -> 30 patterns with category + source, knowledge/15-30, ids enforced by schema enum + validation, evidence field + grounding check, docs/ROADMAP.md; review fixes: clear exit on broken catalog, grounding (min 6 chars, strips "NN |", multi-line), num_ctx 16384 + too-long-code guard (done-check: `python -m pytest -q tests` 18 passed; map_orderbook -> node_container + heap_alloc_in_loop; stringstream_parser -> text_parsing + string_building; non-C++ -> not_cpp)
- [x] 5 (5065a2f; written by Claude in 3 pieces, Brandon approved) app.py Gradio over review_code: code box, 2 demo buttons, Review -> status/message, findings table, dropped findings, rewrite, model/seconds/tokens; gradio 6.33.1 on Python 3.14 review fixes 7e11a97 (dropped findings labelled) + tests for catch-all, missing demo file, build_ui; /code-review fixes aa26b34 (escape model text) + the demo-load race fix (done-check: `python -m pytest -q tests` 28 passed; `python app.py` on 127.0.0.1:7860, both demos reviewed in Chrome with Review clicked right after the demo button: map_orderbook 4 findings 22.2 s, stringstream_parser 2 findings 13.0 s; evidence/step5-*)
- [ ] 6 verify.py step 1: compile rewrite, show g++ errors
- [ ] README (7 sections) right after step 6: non-droppable

## Current task
GOAL: Tier 1 step 5. A Gradio page where you paste C++, click Review, and see the review.
SYMPTOM: the reviewer only runs on the CLI (`python reviewer.py <file>`).
WHERE: new `app.py` (UI only) over `reviewer.review_code()`; new `tests/test_app.py`; `gradio` in requirements.txt.
CONSTRAINTS: one-sentence comment per function; every call wrapped, no traceback ever shown (ProviderError -> message); no logic in the UI that belongs in reviewer.py; Claude writes in small explained pieces, Brandon approves.
DONE-CHECK: `python -m pytest -q tests` green (incl. app handler tests via fake_ask: valid review -> table rows; ProviderError -> friendly message; empty input -> message); `python app.py` serves on 127.0.0.1:7860.
EVIDENCE: evidence/step5-map_orderbook.jpg + step5-stringstream_parser.jpg (real Ollama run), evidence/step5-handler.txt (handler output on both demos).
OUT OF SCOPE: provider dropdown (step 9), Optimize button / agent (step 8), compile (step 6), chat (step 10).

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

## Next session starts with
Tier 1 step 6: verify.py step 1, compile the rewrite with `g++ -O2 -std=c++20 -pthread`, show g++ errors in the UI.
