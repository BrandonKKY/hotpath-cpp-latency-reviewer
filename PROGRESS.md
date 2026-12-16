# Progress
Status: Baseline committed (patterns, catalog, knowledge). App code not started. Nothing pushed yet.

## Milestones (from context/HotPath_Build_Plan.md, Tier 1)
- [x] 1 (a6e6966, pushed 16 Dec) Repo + .gitignore + .env.example + first commit + first push (done-check: `git ls-files` lists .env.example, not .env; `git ls-remote --heads origin` shows main)
- [x] 2 (all 4 checks pass, 16 Dec; written by Claude at Brandon's request) providers.py: ollama_ask (OLLAMA_HOST/OLLAMA_MODEL from .env) + fake_ask + ProviderError; gemini_ask/with_backup moved to step 9 (done-check: `python providers.py` answers; bad OLLAMA_HOST -> "isn't running" message, bad OLLAMA_MODEL -> "ollama pull" message, no traceback; fake_ask JSON parses)
- [x] 3 (16 Dec; written by Claude at Brandon's request) prompts.py SYSTEM_PROMPT (ICCO) + schema.py validation + reviewer.py 1 retry + examples/ (done-check: `python -m pytest -q tests` 6 passed; `python reviewer.py examples\map_orderbook.cpp` 3 findings, `...stringstream_parser.cpp` 1 finding, non-C++ text -> not_cpp)
- [ ] 4 catalog.json injected; unknown ids rejected
- [ ] 5 app.py Gradio: paste code -> findings + rewrite, 2 demo snippets
- [ ] 6 verify.py step 1: compile rewrite, show g++ errors

## Current task
GOAL: Finish Tier 1 step 1 so the repo meets the GitHub criterion's file requirements.
SYMPTOM: Repo and .gitignore exist (.env ignored since the first commit), but no .env.example and nothing pushed (origin/main is "gone").
WHERE: repo root: .env.example (new), .gitignore (check only).
CONSTRAINTS: placeholder values only, never a real key; Brandon writes .env himself; push only with his OK.
DONE-CHECK: `git ls-files | Select-String env` shows only .env.example; `git check-ignore .env` prints .env; `git ls-remote --heads origin` shows refs/heads/main.
OUT OF SCOPE: requirements.txt contents beyond what step 2 needs, any Python code.

## Decisions
- Provider change (16 Dec, Brandon): Ollama is primary (OLLAMA_MODEL from .env, default qwen2.5-coder:7b, pulled locally). Gemini (GEMINI_API_KEY) is an optional fallback. Claude API is not used. This replaces the Claude-primary decision in CLAUDE.md rule 5 and CAPSTONE_BRIEF.md §6/§9, which are now stale.
- Rubric check (16 Dec): README is a pass/fail criterion but sits in Tier 3 step 15, the "drop first" slot. Treat README + requirements.txt + slides/video as non-droppable.

- Step 3: Ollama structured output (JSON Schema in `format`), temperature 0, seed 42. In the schema, findings come before message; with message first, qwen2.5-coder:7b wrote "already efficient" and found 0 issues on both demos.
- OPEN for step 4: catalog.json's 14 paper patterns have no id for the demos' main problems (std::map/node container, heap alloc in loop, stringstream/stod parsing). Add catalog entries for these, or the demos' findings get rejected.
- Pytest added early (plan had it in Tier 3) because it is the done-check for the retry logic.

## Next session starts with
Tier 1 step 4: decide catalog entries for the demo problems (see Decisions), inject catalog.json, reject unknown pattern ids.
