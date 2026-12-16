---
id: syscall_on_hot_path
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# System calls and clock reads on the hot path

**Why it's slow:** Calls that enter the kernel or are slow to read (system_clock::now on some systems, gettimeofday, sleep/yield, file or socket calls, mutexes that block) add microseconds and jitter.

**Fix:** Read time with steady_clock or the TSC once per event batch, move I/O and sleeps off the hot thread, busy-poll instead of blocking.

**How to spot it in code:** now()/time()/gettimeofday() several times per message; std::this_thread::sleep_for or yield in the hot loop; file writes in handlers.

**Caveat:** rdtsc needs a constant, invariant TSC and calibration. Review-only: the run() harness can't measure system effects.

**Benchmark:** None: review-only, not measured by the run() harness yet.
