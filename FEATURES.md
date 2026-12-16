# Features
| Capability | How to demonstrate it | Evidence |
|---|---|---|
| Review C++ on the CLI (findings, grounding, retry) | `python reviewer.py examples/map_orderbook.cpp` | (step 4, PROGRESS.md) |
| Web UI: paste code or load a demo, Review -> findings table, dropped findings, rewrite, model/seconds/tokens | `python app.py`, open http://127.0.0.1:7860, click a Demo button then Review | evidence/step5-map_orderbook.jpg, evidence/step5-stringstream_parser.jpg, evidence/step5-handler.txt, evidence/step5-race-before-fix.jpg |
| Unit tests for retry, schema, grounding | `python -m pytest -q tests` | (step 4, PROGRESS.md) |
| Compile check: original + rewrite with g++ -O2 -std=c++20 -pthread, errors with line numbers, timeout, no traceback | `python verify.py examples/broken.cpp`; in the page click Demo: broken code then Review | evidence/step6-verify-cli.txt, evidence/step6-broken.jpg, evidence/step6-map_orderbook.jpg |
| Compile refuses code that pulls in non-standard files (#include/#embed/#line), so .env can't show in errors | `python -m pytest -q tests/test_verify.py -k leak` | evidence/step6-verify-cli.txt (section 7) |
