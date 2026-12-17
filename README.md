# HotPath: a C++ latency reviewer that checks its own advice

HotPath reviews a C++ function for latency problems that come up often in trading code: node-based
containers, heap allocation in a loop, text parsing, logging on the hot path and 26 more. Each finding
names a pattern from a fixed 30-entry catalog (`catalog.json`) and quotes the line it is about.
Then HotPath doesn't trust the AI: it compiles the original and the AI's rewrite with g++, runs both on
the same inputs, and shows PASS only if they return the same result, along with how much faster the
rewrite really is.

Everything runs on your own machine. The model is local (Ollama), so no code leaves the PC.

## Problem Statement

Low-latency C++ (market making, order books, market data handlers) is slow for a small set of
recurring reasons, and new developers learn them one code review at a time. A general chatbot can
point them out, but it also invents problems, cites code that isn't there, and writes "faster"
rewrites that are wrong. With a 7B model, both demo rewrites compiled and looked plausible: one
returned 0 for every input, the other crashed.

HotPath is for a junior quant developer or student who wants a second reviewer they can check.
AI is the right tool for spotting a pattern in unfamiliar code and drafting a fix. A compiler and a
test harness are the right tools for deciding whether that fix is correct. HotPath uses both.

## Technology Stack

| Part | What | Why |
|---|---|---|
| Language | Python 3.10+ (tested on 3.14) | Course requirement |
| Model | [Ollama](https://ollama.com) running `qwen2.5-coder:7b` locally, called over HTTP with `requests` | Free, offline, code stays on the machine |
| Structured output | Ollama JSON Schema output + `schema.py` validation + 1 retry | The catalog ids are an enum, so the model can't invent a pattern |
| Compiler | MinGW-w64 g++ 16.2 (WinLibs), `-O2 -std=c++20 -pthread` | Builds the original and the rewrite |
| Harness | `bench/template.cpp` + `verify.py` | Same inputs for both versions: 10 fixed (4 random sizes + sorted, reverse-sorted, all-equal, all-max, duplicates) and 100 generated from a new recorded seed per check (sizes 0-4096, 10 value profiles), a failing input shrunk to its smallest failing prefix; output compared, best-of-5 timing |
| UI | Gradio 6 | Web page on `127.0.0.1:7860` |
| Config | `python-dotenv` (`.env`) | Model and host settings, no secrets in code |
| Sanitizers (optional) | Linux g++ in WSL, `-fsanitize=address,undefined` | MinGW has no ASan/UBSan; a rewrite that reads out of bounds or overflows FAILs even if its output matched |
| Tests | pytest + Hypothesis (`tests/`, 90+ tests, no model calls) | `fake_ask` stands in for the model |

Files: `prompts.py` (the `SYSTEM_PROMPT`), `providers.py` (model calls), `reviewer.py` (review +
grounding check), `schema.py`, `verify.py` (compile, run, compare, time), `app.py` (the page),
`detectors.py` (fixed checks for 16 patterns, shown as "(rule)"), `mcp_server.py` (MCP tools `compile_and_bench` and `lookup_pattern` for Claude Desktop or MCP Inspector: `python mcp_server.py`), `runlog.py` (saves each Optimize run to `runs/<id>/trace.jsonl`), `evals/run.py` (scores the reviewer on labelled snippets), `catalog.json` + `knowledge/` (the 30 patterns), `examples/` (demo snippets).

## Setup Instructions

Tested on Windows 11 with PowerShell. The commands below are PowerShell.

1. Install **Python 3.10 or newer** from https://www.python.org and tick "Add python.exe to PATH".
2. Install **Ollama** from https://ollama.com, then download the model (about 4.7 GB; 8 GB of RAM is enough):
   ```powershell
   ollama pull qwen2.5-coder:7b
   ```
3. Install **g++** for the compile and run checks: download the WinLibs build
   "GCC (POSIX threads) + MinGW-w64 (UCRT)" for Win64 from https://winlibs.com, unzip it (for
   example to `C:\mingw64`), and add `C:\mingw64\bin` to your PATH. Check it with `g++ --version`.
   It must be the full WinLibs folder: HotPath also uses its `nm` and `objcopy`.
4. Get the code:
   ```powershell
   git clone https://github.com/BrandonKKY/hotpath-cpp-latency-reviewer.git
   cd hotpath-cpp-latency-reviewer
   ```
5. Create a virtual environment and install the dependencies:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
   If PowerShell refuses to run `Activate.ps1`, run
   `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once and try again.
6. Create your settings file. The defaults work if Ollama runs on the same PC:
   ```powershell
   Copy-Item .env.example .env
   ```
7. Check that everything works (takes about 2 minutes, calls no model):
   ```powershell
   python -m pytest -q tests
   ```
8. Start the app and open http://127.0.0.1:7860 in a browser:
   ```powershell
   python app.py
   ```
9. Optional: ASan/UBSan checks. Install WSL with Ubuntu (`wsl --install -d Ubuntu`), then inside it
   `sudo apt install g++ python3`. Without it every check still runs and says "Sanitizers not run".
   `$env:HOTPATH_SANITIZE="0"` turns the stage off; `$env:HOTPATH_WSL_DISTRO` picks another distro.

## Usage Examples

**1. Review an order book in the web page.** Run `python app.py`, open http://127.0.0.1:7860, click
**Demo: map order book**, then **Review**. After about 20 seconds the page shows the findings table, the
AI's rewrite, and the "Run on the same inputs" section with PASS or FAIL. **Optimize** does the same,
then sends a failing rewrite back to the model (up to 3 fixes) and ends with ACCEPT, STOP or ESCALATE
(on the command line: `python agent.py examples/map_orderbook.cpp`). The review alone on the
command line:

```text
> python reviewer.py examples/map_orderbook.cpp
examples/map_orderbook.cpp: status=ok, 4 findings, attempts=1, 2336 in / 711 out tokens, 22.1 s, qwen2.5-coder:7b
message: Rewritten to use a flat array for the order book, avoiding heap allocations and deallocations on the hot path.
  line   9 [high  ] node_container: `std::map<double, int*, std::greater<double>> book;` Using a map for a toy order book is inefficient ...
  line  10 [high  ] heap_alloc_in_loop: `for (uint64_t v : input) {` Heap allocation inside a loop is slow ...
  ...
```

**2. Check a rewrite yourself.** Give `verify.py` the original and a rewrite. It builds both, runs
them on the same inputs, and times them. `examples/map_orderbook_fast.cpp` is a hand-written fix:

```text
> python verify.py --bench examples/map_orderbook.cpp examples/map_orderbook_fast.cpp
original examples/map_orderbook.cpp: ran, median 2.784 ms, p90 3.121 ms, max 3.451 ms over 75 calls
rewrite  examples/map_orderbook_fast.cpp: ran, median 0.049 ms, p90 0.053 ms, max 0.066 ms over 75 calls
speed-up: 60.04x
PASS: same output on all 10 fixed and 100 generated inputs (seed 2785947374) and the timed inputs. ASan/UBSan: clean. (11.4 s)
```

**3. Code that doesn't compile.** In the page click **Demo: broken code**, then **Review**, or on the
command line run `python verify.py examples/broken.cpp`. The g++ errors come back with line numbers
and the app keeps running:

```text
> python verify.py examples/broken.cpp
examples/broken.cpp: does NOT compile (0.37 s)
snippet.cpp:7:40: error: expected ';' before 'return'
```

**4. Replay the demo offline.** `cassettes/demo/` holds the model's answers from one real Optimize
run, so the demo repeats exactly with no model and no network (the rewrites are still built and run):

```text
> $env:HOTPATH_REPLAY="cassettes/demo"; python agent.py examples/map_orderbook.cpp
replay: model answers from ...\cassettes/demo
...
ESCALATE: The model sent back a rewrite it had already tried. A person should look at it.
```

Every trace starts with the versions it ran with (model digest, prompt hashes, g++, git commit).
Record your own with `HOTPATH_RECORD=DIR`; the evals take `--record DIR` / `--replay DIR`.

**5. Block a commit on a fixed-check finding.** `hotpath_cli.py check` runs only the deterministic
detectors (no model), exits 1 on a finding that isn't in the baseline and 0 otherwise, and can write
SARIF. `.pre-commit-hooks.yaml` and `docs/OPERATIONS.md` show the hook and the baseline:

```text
> python hotpath_cli.py check examples/map_orderbook.cpp
hotpath: 2 new finding(s), 0 in the baseline, 1 file(s)
examples/map_orderbook.cpp:9: node_container: std::map<double, int*, std::greater<double>> book;  // price -> heap-allocated size
examples/map_orderbook.cpp:15: heap_alloc_in_loop: book[price] = new int(size);
```

Your own code must define exactly this function, which the harness calls:

```cpp
uint64_t run(const std::vector<uint64_t>& input);
```

## Known Limitations

1. **The 7B model's rewrites are often wrong**, and some findings are weak (for example, a
   `missing_reserve` on a `std::map`). HotPath catches a wrong rewrite (FAIL, with the input where the
   outputs differ), and **Optimize** sends that failure back to the model up to 3 times. On both demos
   the 7B model resent the same wrong fix or failed the same way again, so Optimize stops with
   ESCALATE instead of accepting it (`evidence/step8-agent-cli.txt`, 3 prompt variants tried).
   Optimize also sends back a rewrite that is correct but measurably slower (every run slower).
2. **Only one function shape is supported**: `uint64_t run(const std::vector<uint64_t>&)`. Real code
   needs a harness written for its own signature.
3. **Snippets run natively, not in a sandbox.** An allow-list on the compiled object refuses files, the
   shell, environment variables and threads, but inline assembly could get past it. Only review code
   you would run yourself.
4. **Windows only so far.** The run checks were built and measured with MinGW g++ on Windows 11.
   Timings on a laptop are noisy: identical code measured up to 2.56x apart on the eval snippets. So a
   speed-up is claimed only when every run of the rewrite beat every run of the original (4+ runs each;
   a slow snippet that fits fewer runs needs every run 3x apart);
   otherwise it is "within noise" (`evidence/gap3-rules.txt`). Small real gains (about 1.1x) are missed.
   Times are per call of `run()` on a whole 65,536-value input (median, p90, max over 75 calls), not
   per message: a rare slow message (a map node allocation, a vector regrow) is averaged away. A
   per-message p99/p99.9 needs the harness to time each message, which waits for a config that says
   what one message is (gap 6); until then no p99 is claimed.
   The timed input is uniform random by default. `$env:HOTPATH_TIME_INPUT="market"` times on synthetic
   market-shaped input instead (prices near a drifting mid, bursts at one level, rare jumps; made up, not
   a recorded feed). The input changes the answer: the order book fix is 64x on uniform input and 18x on
   market-shaped input (`evidence/gap3-input-shape.txt`), so quote a speed-up with its input.
5. **Findings are weaker on code nobody tuned on.** On the 15 tuning snippets precision is 81.2% and
   recall 86.7%; on 27 held-out snippets (21 labelled blind) they were 66.7% [44-84] and 57.1% [37-76],
   95% Wilson intervals (`evidence/gap1-baseline-heldout.txt`), and are 70.0% [48-85] and 66.7% [45-83]
   with the 5 newer detectors (`evidence/gap8-heldout.txt`). Those detectors were kept by their held-out
   score, so held-out is now a validation set, not a blind one. The only blind number left is a 20-snippet
   lockbox, sealed by hash and scored once, at the end (`python evals/run.py --set lockbox --final`).
6. **Ollama only.** The Gemini fallback in the plan isn't built yet, so if Ollama is down the review
   fails with a clear message (the compile check still runs).

## Future Improvements

1. **A stronger model for the fix step** (the planned Gemini fallback, or a larger local model), since
   the 7B model can find a problem but can't repair its own rewrite.
2. **A sandbox for running snippets** (Docker with no network and a read-only filesystem), then Linux
   support and p50 / p99 timings instead of the median only. The full list is in `docs/ROADMAP.md`.
