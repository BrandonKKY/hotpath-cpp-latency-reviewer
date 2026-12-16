---
id: exceptions_on_hot_path
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Exceptions for control flow

**Why it's slow:** Throwing an exception is very slow (thousands of cycles: allocation plus stack unwinding); using throw/catch for expected cases like 'order rejected' puts that on the hot path.

**Fix:** Return error codes, std::optional or std::expected for expected failures; keep exceptions for truly exceptional cases.

**How to spot it in code:** throw inside loops or per-message handlers for routine outcomes; try/catch around code that fails often; std::stoi relying on exceptions for bad input.

**Caveat:** A try block that never throws is almost free with the zero-cost model; the cost is in the throw.

**Benchmark:** None: review-only, not measured by the run() harness yet.
