---
id: simd
source: Bilokon & Gunduz (2023), "C++ Design Patterns for Low-latency Applications Including High-frequency Trading", arXiv:2309.04259. Notes written in my own words.
---
# SIMD vectorisation

**Why it's slow:** Processing one element per instruction leaves most of the CPU's vector width unused.

**Fix:** Write simple, contiguous loops the compiler can auto-vectorise, or use SSE/AVX intrinsics for proven hot spots.

**How to spot it in code:** Element-wise array maths (add, scale, compare) over contiguous data written in a way the compiler can't vectorise (aliasing, branches, function calls).

**Caveat:** Intrinsics are platform-specific and harder to maintain; GCC -O2/-O3 often vectorises the plain loop already.

**Benchmark:** `patterns/p12_*.cpp` (run `python patterns/run_patterns.py p12`).
