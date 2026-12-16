---
id: logging_on_hot_path
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Synchronous logging or I/O on the hot path

**Why it's slow:** std::cout, printf, std::endl (which flushes) and synchronous log calls do formatting and system calls, adding microseconds and big jitter.

**Fix:** Log asynchronously: push a small binary record to a lock-free queue and format it on another thread; use '\n' instead of std::endl.

**How to spot it in code:** std::cout / printf / std::cerr / logger calls inside the per-event path; std::endl in loops.

**Caveat:** Some logs (risk, compliance) must be durable; async logging must still guarantee they are written.

**Benchmark:** None: review-only, not measured by the run() harness yet.
