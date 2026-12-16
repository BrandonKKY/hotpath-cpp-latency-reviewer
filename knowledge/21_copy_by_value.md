---
id: copy_by_value
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Unneeded copies

**Why it's slow:** Passing large objects (vectors, strings, structs) by value, copying in range-for loops, or returning by copy without move duplicates memory and allocations.

**Fix:** Take const T& for read-only arguments, use for (const auto& x : v), and std::move when transferring ownership.

**How to spot it in code:** Function parameters like std::vector<T> v or std::string s that are only read; for (auto x : container) over non-trivial types.

**Caveat:** Small trivially copyable types (ints, small structs) are cheaper by value than by reference.

**Benchmark:** None: review-only, not measured by the run() harness yet.
