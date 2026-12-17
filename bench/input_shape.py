"""Input-shape check: does timing on market-shaped input instead of uniform random change the verdicts?"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import verify

BRANCHY = """#include <cstdint>
#include <vector>
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t s = 0;
    for (uint64_t v : input) { if (v & 1024) s += v; else s ^= v; }
    return s;
}
"""
BRANCHLESS = """#include <cstdint>
#include <vector>
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t s = 0;
    for (uint64_t v : input) { uint64_t m = 0 - ((v >> 10) & 1); s = (m & (s + v)) | (~m & (s ^ v)); }
    return s;
}
"""


def read(name):
    """Return the text of examples/<name>."""
    with open(os.path.join(ROOT, "examples", name), encoding="utf-8") as f:
        return f.read()


def pairs():
    """Return (name, original, rewrite) for the order book fix, a branch fix, and an identical A/A pair."""
    book = read("map_orderbook.cpp")
    return [("orderbook map->flat", book, read("map_orderbook_fast.cpp")),
            ("branch -> branchless", BRANCHY, BRANCHLESS),
            ("orderbook A/A", book, book)]


def main(rounds):
    """Time every pair `rounds` times on each input shape and print speed-up and verdict per run."""
    rows = []
    for shape in ("uniform", "market"):
        os.environ["HOTPATH_TIME_INPUT"] = shape
        for name, original, rewrite in pairs():
            for k in range(rounds):
                r = verify.check(original, rewrite, gen_seed=1000 + k)
                rows.append({"shape": shape, "pair": name, "verdict": r["verdict"], "speedup": r["speedup"],
                             "direction": r["direction"], "time_input": r.get("time_input")})
                print(f"{shape:8} {name:22} {r['verdict']}  {r['speedup'] or 0:7.2f}x  {r['direction']}", flush=True)
    print("\nsummary (median speed-up, verdict 'faster' count)")
    for shape in ("uniform", "market"):
        for name, _, _ in pairs():
            got = [x for x in rows if x["shape"] == shape and x["pair"] == name]
            ups = sorted(x["speedup"] or 0 for x in got)
            faster = sum(x["direction"] == "faster" for x in got)
            print(f"{shape:8} {name:22} median {ups[len(ups) // 2]:7.2f}x  faster {faster}/{len(got)}")
    return rows


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    out = main(n)
    if len(sys.argv) > 2:
        with open(sys.argv[2], "w", encoding="utf-8") as f:
            json.dump(out, f, indent=1)
