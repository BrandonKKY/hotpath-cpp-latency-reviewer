---
id: spsc_ring_buffer
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Disruptor-style SPSC ring buffer

**Why it's slow:** A mutex-protected std::queue between threads locks on every message and allocates as it grows.

**Fix:** Use a pre-allocated power-of-two ring buffer with one producer and one consumer, only two atomic indices, and head/tail on separate cache lines.

**How to spot it in code:** std::queue/std::deque + std::mutex (+ condition_variable) to pass market data or orders between threads.

**Caveat:** Fixed capacity: decide what to do when full (spin, drop, back-pressure). Only safe for exactly one producer and one consumer.

**Benchmark:** `patterns/p14_*.cpp` (run `python patterns/run_patterns.py p14`).
