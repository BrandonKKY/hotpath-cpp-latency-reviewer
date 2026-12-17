"""Power check for the timing rule: pairs with a known true speed-up (k_slow vs k_fast sink writes per element)."""
import json, os, sys
ROOT = sys.argv[1]  # usage: python bench/power_pairs.py REPO_ROOT OUT.json
sys.path.insert(0, ROOT)
os.environ.setdefault("HOTPATH_SANITIZE", "0")
import verify

def code(k):
    """Return a sum that also writes a volatile sink k times per element (same output for every k)."""
    return ("#include <cstdint>\n#include <vector>\nuint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
            f"  volatile uint64_t sink = 0;\n  for (auto v : input) {{ s += v; for (uint64_t j = 0; j < {k}; ++j) sink = v ^ j; }}\n  return s;\n}}\n")

out = {}
for slow, fast in ((8, 2), (3, 2), (5, 4), (11, 10)):
    rows = []
    for t in range(10):
        r = verify.check(code(slow), code(fast))
        if r["verdict"] == "PASS" and r["speedup"]:
            rows.append({"best run median": r["speedup"], "original_runs": r["original"]["times"], "rewrite_runs": r["rewrite"]["times"]})
        print(f"k {slow} vs {fast} trial {t + 1}: {r['speedup']}", flush=True)
    out[f"{slow}vs{fast}"] = rows
json.dump(out, open(sys.argv[2], "w"), indent=1)
