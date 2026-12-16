---
id: float_double_mixing
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# Avoid mixing float and double

**Why it's slow:** A double literal like 1.1 in float maths promotes every element to double and back, adding conversions and halving SIMD width.

**Fix:** Use float literals (1.1f) and float functions consistently, or use double everywhere.

**How to spot it in code:** float variables combined with unsuffixed decimal literals or double variables in a hot loop.

**Caveat:** Precision changes slightly; confirm the result is still acceptable.

**Benchmark:** `patterns/p11_*.cpp` (run `python patterns/run_patterns.py p11`).
