# Features
| Capability | How to demonstrate it | Evidence |
|---|---|---|
| Review C++ on the CLI (findings, grounding, retry) | `python reviewer.py examples/map_orderbook.cpp` | (step 4, PROGRESS.md) |
| Web UI: paste code or load a demo, Review -> findings table, dropped findings, rewrite, model/seconds/tokens | `python app.py`, open http://127.0.0.1:7860, click a Demo button then Review | evidence/step5-map_orderbook.jpg, evidence/step5-stringstream_parser.jpg, evidence/step5-handler.txt, evidence/step5-race-before-fix.jpg |
| Unit tests for retry, schema, grounding | `python -m pytest -q tests` | (step 4, PROGRESS.md) |
| Compile check: original + rewrite with g++ -O2 -std=c++20 -pthread, errors with line numbers, timeout, no traceback | `python verify.py examples/broken.cpp`; in the page click Demo: broken code then Review | evidence/step6-verify-cli.txt, evidence/step6-broken.jpg, evidence/step6-map_orderbook.jpg |
| Compile refuses code that pulls in non-standard files (#include/#embed/#line), so .env can't show in errors | `python -m pytest -q tests/test_verify.py -k leak` | evidence/step6-verify-cli.txt (section 7) |
| Run both versions on the same 5 seeded inputs, compare output (PASS/FAIL with the first differing input), time them (best-of-5 alternating, noise band) | `python verify.py --bench examples/map_orderbook.cpp <rewrite.cpp>`; in the page: Demo then Review, see "Run on the same inputs" | evidence/step7-bench-cli.txt, evidence/step7-map_orderbook-fail.jpg, evidence/step7-stringstream_parser-crash.jpg |
| Refuse to run code that calls the shell, files, environment, threads or raw output (checked on the compiled object) | `python -m pytest -q tests/test_bench.py -k forbidden` | evidence/step7-bench-cli.txt (section 3) |
| README a stranger can follow (7 sections, numbered setup, 3 usage examples) | `python -m pytest -q tests/test_readme.py`; follow README.md in a fresh clone | evidence/readme-clean-run.txt |
| Optimize: check the rewrite, feed the failure back up to 3 times, ACCEPT/STOP/ESCALATE | `python agent.py examples/map_orderbook.cpp`; in the page: Demo then Optimize | evidence/step8-agent-cli.txt, evidence/step8-optimize.jpg |
| Evals: 15 labelled snippets (3 clean), precision/recall per pattern (right id AND right line), rewrite PASS-and-faster, why each rewrite failed | `python evals/run.py --model qwen2.5-coder:7b` | evidence/evals-baseline-7b.txt, evidence/evals-7b-failures.txt, evidence/evals-snippets-selfcheck.txt |
| Keyword gate: a finding is dropped (with the reason shown) when its pattern's keywords aren't on the cited line +-1 (or anywhere, for type-based patterns) | `python -m pytest -q tests/test_reviewer.py -k gate`; `python reviewer.py examples/map_orderbook.cpp` | evidence/evals-7b-keyword-gate.txt |
| #include lines the rewrite dropped are put back from the original before it is checked | `python -m pytest -q tests/test_reviewer.py -k include` | evidence/evals-7b-includes.txt |
| Edge-case inputs: sorted, reverse-sorted, all-equal, all-max, duplicates (a rewrite wrong only there FAILs naming the input) | `python -m pytest -q tests/test_bench.py -k edge_input` | evidence/loop-4-edge-inputs.txt |
