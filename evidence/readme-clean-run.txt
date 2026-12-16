# README followed in a fresh clone + fresh venv (2026-12-16 21:35, Windows 11, PowerShell 5.1)
# Step 4 (git clone of the local work branch, since it isn't pushed yet)

> git log --oneline -1
e1d955a Add the 7-section README with a test that checks its sections, files and examples

# Step 5
> python -m venv .venv
> .venv\Scripts\Activate.ps1
> (Get-Command python).Source
C:\Users\Acer\AppData\Local\Temp\claude\s\684887859750\scratchpad\fresh\hotpath-cpp-latency-reviewer\.venv\Scripts\python.exe
> pip install -r requirements.txt  (last 2 lines)
[notice] A new release of pip is available: 26.0.1 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip

# Step 6
> Copy-Item .env.example .env
# Step 7
> python -m pytest -q tests  (last line)
101 passed in 156.27s (0:02:36)

# Step 8
> python app.py   (started in the background, then fetched)
> curl.exe -s -o NUL -w "%{http_code}" http://127.0.0.1:7860
200
page contains 'Demo: map order book': True
# Usage example 1 (CLI)
> python reviewer.py examples/map_orderbook.cpp
examples/map_orderbook.cpp: status=ok, 4 findings, attempts=1, 2336 in / 711 out tokens, 22.2 s, qwen2.5-coder:7b
message: Rewritten to use a flat array for the order book, avoiding heap allocations and deallocations on the hot path.
  line   9 [high  ] node_container: `std::map<double, int*, std::greater<double>> book;` Using a map for a toy order book is inefficient for a hot path. Maps are node-based containers and have high overhead compared to flat arrays or vectors.
  line  10 [high  ] heap_alloc_in_loop: `for (uint64_t v : input) {` Heap allocation inside a loop is slow and can cause frequent garbage collection.
  line  14 [medium] missing_reserve: `auto it = book.find(price);` The map is growing without reserve, which can cause frequent reallocations and copies.
  line  26 [high  ] heap_alloc_in_loop: `for (auto& [price, size] : book) delete size;` Heap deallocation inside a loop is slow and can cause frequent garbage collection.

# Usage example 2
> python verify.py --bench examples/map_orderbook.cpp examples/map_orderbook_fast.cpp
original examples/map_orderbook.cpp: ran, best median 2.854 ms
rewrite  examples/map_orderbook_fast.cpp: ran, best median 0.035 ms
speed-up: 82.49x
PASS: same output on all 5 inputs and the timed inputs. (3.6 s)

# Usage example 3
> python verify.py examples/broken.cpp
examples/broken.cpp: does NOT compile (0.38 s)
snippet.cpp: In function 'uint64_t run(const std::vector<long long unsigned int>&)':
snippet.cpp:7:40: error: expected ';' before 'return'
    7 |     for (uint64_t v : input) total += v
      |                                        ^
      |                                        ;
    8 |     return totl;
      |     ~~~~~~                              
snippet.cpp:9:1: warning: no return statement in function returning non-void [-Wreturn-type]
    9 | }
      | ^

