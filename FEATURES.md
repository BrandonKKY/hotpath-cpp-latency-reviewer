# Features
| Capability | How to demonstrate it | Evidence |
|---|---|---|
| Review C++ on the CLI (findings, grounding, retry) | `python reviewer.py examples/map_orderbook.cpp` | (step 4, PROGRESS.md) |
| Web UI: paste code or load a demo, Review -> findings table, dropped findings, rewrite, model/seconds/tokens | `python app.py`, open http://127.0.0.1:7860, click a Demo button then Review | evidence/step5-map_orderbook.jpg, evidence/step5-stringstream_parser.jpg, evidence/step5-handler.txt, evidence/step5-race-before-fix.jpg |
| Unit tests for retry, schema, grounding | `python -m pytest -q tests` | (step 4, PROGRESS.md) |
