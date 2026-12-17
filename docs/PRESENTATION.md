# HotPath presentation: script, demo checklist, Q&A

Fri 18 Dec 2026, 3pm. 10 minutes of slides and demo, then 5 minutes of Q&A.
Slides are due on Moodle by 9am. The deck is in Canva (5 slides, white with an orange accent).

Timing: slides 1–3 take about 4 minutes, the demo about 4 minutes, slides 4–5 about 2 minutes.

---

## Script

Say it in your own words. The lines are a guide, not something to read out.

### Slide 1: Title (about 20 s)

> Hi, I'm Brandon. My project is HotPath, a reviewer for low-latency C++.
> The idea fits in one line: the AI suggests, and the compiler and a test harness decide.
> I'll show you why I built it that way, how it works, and then run it live.

### Slide 2: The problem (about 60 s)

> I'm starting as a quant developer, and in trading the code that handles every market update
> has to be fast. That code tends to be slow for the same handful of reasons: a `std::map` where
> a flat array would do, memory allocated inside the loop, a branch the CPU can't predict.
>
> So the people I built it for are junior quant devs and students writing order books or
> market-data handlers, who want a second pair of eyes before a senior reviews their code.
>
> AI is a good fit, because these patterns are well known and a model can spot them in seconds.
> But here's what surprised me. Early on, I asked the model to rewrite two of my demo functions.
> Both rewrites compiled and looked perfectly reasonable. One returned zero for every input.
> The other crashed. You'd never catch that by reading it.
>
> So HotPath doesn't trust the AI on its own. It uses the AI for ideas, and proves every idea.

### Slide 3: How it works (about 90 s)

> Here's the pipeline, left to right.
>
> One: you paste a single hot function, either in the web page or on the command line.
>
> Two: a local 7-billion-parameter model, qwen2.5-coder, reviews it. It can only pick problems
> from a catalog of 30 known patterns, and it has to answer in strict JSON. If the JSON is
> broken, it gets retried.
>
> Three: grounding. Every finding has to quote the real line it's about. If the quote isn't in the
> code, the finding is thrown away. On top of that, 16 fixed rules check for the common patterns,
> so a finding the model misses still shows up.
>
> Four, the important one: verify. g++ builds the original and the rewrite, runs both on the same
> 110 inputs, 10 edge cases and 100 random ones, checks they give the same answer, runs them under
> address and undefined-behaviour sanitizers, and times them.
>
> Five: a verdict, PASS or FAIL. In optimize mode, a failure goes back to the model with the exact
> input that broke it, up to three tries, and then it stops or tells you to escalate to a human.
>
> Underneath, almost every piece comes from the course: the system prompt, structured output,
> grounding, evals, running a local model with Ollama, MCP tools and the agent loop. And it all
> runs locally, so your code never leaves your machine.
>
> Let me show you.

### Live demo (about 4 min): see the checklist below

### Slide 4: Results (about 45 s)

> So how good is it? I measured it on 27 snippets I kept out of tuning.
>
> Precision is 70%: when it flags something, it's usually the right pattern on the right line.
> Recall is 67%: it finds about two in three of the labelled problems. These are small samples,
> so I report the 95% intervals as well. They're wide, and I'd rather show that than hide it.
>
> The number in orange is the honest one. Only 37% of the AI's rewrites were both correct and
> faster. 74% were correct. That gap is exactly why the harness exists: it catches the rest before
> you ever see them as a "fix".
>
> And when it does work, it can be big, but the input matters. The order book fix is 64 times
> faster on random input, and 18 times on input shaped like market data, where prices cluster
> near the mid. Same fix, same harness; random prices just make `std::map` look worse than it is.
> So HotPath says which input a speed-up was measured on.
>
> How it was built: one small tested commit at a time, then "production gaps", six of eight
> done so far, each kept only if the eval didn't get worse. There are 500 tests, and CI runs
> on every push. The two left are a sandbox and support for any function signature.

### Slide 5: What I learned (about 45 s)

> The biggest lesson: don't try to make the AI more convincing, make it checkable.
>
> The hard part was that the model's rewrites looked right and often weren't. My first instinct
> was to prompt harder. What actually worked was building the harness that proves them.
>
> What I'd do differently: write the blind test set first. My 15 tuning snippets said 87% recall.
> When I wrote fresh snippets, it was 57%. The numbers you tune on flatter you.
>
> Next: a proper sandbox for pasted code, support for any function signature, and per-message
> p99 latency, which is the number a trading desk actually watches.
>
> Thank you. Happy to take questions.

---

## Demo checklist

### The night before / 30 min before

- [ ] `ollama list` shows `qwen2.5-coder:7b`, then `ollama run qwen2.5-coder:7b "hi"` once to load it into memory (the first call is slow).
- [ ] `cd` into the repo, on branch `work/production` (or `main`), and `git status` is clean.
- [ ] `python app.py`, open http://127.0.0.1:7860, click **Demo: map order book** → **Review** once as a warm-up.
- [ ] A second terminal is open in the repo for the command-line parts.
- [ ] Close other heavy apps (timings and the 7B model both need the CPU).
- [ ] Zoom the browser to about 125% so the room can read the table.
- [ ] Backup ready: `cassettes/demo` exists (the offline replay, see below).

### Live (2 scenarios required, here are 3)

**Scenario 1: order book, the success path (about 2 min)**
1. In the web page click **Demo: map order book**. Say: "a toy order book using `std::map` and `new` per price level."
2. Click **Review**. While it waits (about 20 s): "it's running the local model, then grounding, then the fixed rules."
3. Point at the findings table: pattern, line, quoted code. Say: "every row quotes a real line."
4. Scroll to **Run on the same inputs**: PASS or FAIL and the speedup. Say: "same answers on 110 inputs, sanitizers clean, and timed."
5. If the model's rewrite FAILs, that's fine. Say: "this is the point: it looked right, and the harness caught it." Then show the hand-written fix:
   `python verify.py --bench examples/map_orderbook.cpp examples/map_orderbook_fast.cpp` → about 60x.

**Scenario 2: broken code, the error path (about 45 s)**
1. Click **Demo: broken code** → **Review**.
2. Show the g++ errors with line numbers. Say: "the app never crashes; you get the compiler's real message."

**Scenario 3: pre-commit check, the team use (about 30 s)**
1. In the terminal: `python hotpath_cli.py check examples/map_orderbook.cpp`
2. Say: "only the deterministic rules, no AI, so it's safe to block a commit on. It exits nonzero on a finding."

### If something goes wrong

| Problem | What to do |
|---|---|
| Ollama is slow or hangs | Use the replay: `$env:HOTPATH_REPLAY="cassettes/demo"; python agent.py examples/map_orderbook.cpp`. It replays a recorded model session with no network. Say so out loud: "this is a recorded model response; the compile and tests are live." |
| The web page won't load | Run the same thing on the command line: `python agent.py examples/map_orderbook.cpp` |
| Speedup looks different from the slide | Normal: it was 56–79x across runs on random input (the app's default). Say "timings vary run to run; that's why it repeats them and only claims faster when every run beats every run." |
| Running out of time | Skip scenario 3. Two scenarios is the minimum. |

---

## Q&A material

Short answer first, then one line of detail if they push.

**Why a local 7B model and not GPT or Claude?**
Firm code shouldn't leave the machine, and it's free to run. The catch is the model is weaker, which is exactly why every suggestion is verified.

**How do you know the AI's rewrite is correct?**
I don't trust it. Both versions run on 110 inputs (10 edge cases and 100 random ones) and must give the same output, under address and undefined-behaviour sanitizers. If they differ, it shrinks the failing input to the smallest case and shows it.

**Isn't 110 inputs too few to prove correctness?**
Yes, it's testing, not proof. It catches the common failures (wrong answer, crash, out-of-bounds). Formal equivalence checking would be the next level, and it's out of scope.

**How do you stop the AI from making things up?**
Three checks: it can only pick from a 30-pattern catalog, every finding must quote a line that really exists, and a keyword gate drops findings whose code doesn't match the pattern.

**Why is precision only 70%?**
It's measured on snippets I didn't tune on, so it's the honest number. Tuning snippets said 81%. The interval is wide (48–85%) because the sample is small.

**How do you know "faster" is real and not noise?**
I ran identical code against itself to measure the noise: it can look up to 2.56x different. So HotPath only says "faster" when every rewrite run beats every original run, which happens by chance less than 1% of the time.

**Is 60x realistic?**
On random input, yes: 64x. On synthetic market-shaped input (prices clustered near a drifting mid, bursts at one level) it's 18x. Still a big win, but it shows why you quote a speed-up with the input it was measured on. Set `HOTPATH_TIME_INPUT=market` to time that way.

**What did you use from the course?**
The system prompt (ICCO), structured JSON output with retry, grounding against a catalog, evals with a held-out set, Ollama for a local model, verify-everything testing, an MCP server, and the agent loop with ACCEPT/STOP/ESCALATE.

**Did you try RAG?**
Yes, I measured it and it didn't help on this task, so I took it out. The pattern knowledge is served through an MCP tool instead.

**What can't it do?**
Only one fixed function signature for now, a single function at a time, and timings are per batch rather than per message. Pasted code isn't fully sandboxed yet.

**Would a real trading firm use this?**
As a pre-review assistant for juniors, yes, that's the target. Not as a replacement for a senior reviewer, and not until the sandbox and per-message latency work are done.

**What was the hardest bug?**
The model's rewrites that compiled and looked right but returned wrong answers. That's what turned the project from "a chatbot for C++" into "a harness that checks the chatbot".

**How did you use AI to build it?**
Claude Code wrote most of the code under my review: I set the rules (one change per commit, every change backed by a test or eval) and approved each step.
