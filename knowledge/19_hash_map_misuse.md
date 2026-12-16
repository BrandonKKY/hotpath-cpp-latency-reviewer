---
id: hash_map_misuse
source: HotPath addition, general low-latency practice (not from the Bilokon & Gunduz paper). Notes written in my own words.
---
# Hash map misuse

**Why it's slow:** std::unordered_map allocates a node per entry, rehashes when it grows, and a poor hash or double lookups (find then operator[]) add work to every access.

**Fix:** reserve() to the expected size, do one lookup (try_emplace / the iterator from find), use a good hash, or an open-addressing flat map.

**How to spot it in code:** unordered_map without reserve in a hot loop; find() followed by operator[] or insert on the same key; std::hash on strings per message.

**Caveat:** Open-addressing maps aren't in the standard library; adding a dependency may not be allowed.

**Benchmark:** None: review-only, not measured by the run() harness yet.
