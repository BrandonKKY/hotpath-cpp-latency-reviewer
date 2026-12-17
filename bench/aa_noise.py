"""A/A noise experiment: check each snippet against itself many times and measure how far apart identical code times.

The spread of these ratios is the noise band: a real rewrite must be faster than identical code ever looks.
Run on a quiet machine (no model, no other benchmark):  python bench/aa_noise.py --trials 20 [--pin 2] [--json F]
"""

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HOTPATH_SANITIZE", "0")  # sanitizers don't affect timing; off saves ~7 s per check

import verify  # noqa: E402

SNIPPETS = ["examples/map_orderbook.cpp", "examples/map_orderbook_fast.cpp", "examples/stringstream_parser.cpp"]
EVAL_DIRS = ["evals/snippets", "evals/heldout/snippets"]  # tuning + held-out; never the lockbox


def eval_snippets():
    """Return the tuning and held-out snippet paths (relative to the repo), sorted; the lockbox is never read."""
    return [f"{d}/{name}" for d in EVAL_DIRS for name in sorted(os.listdir(os.path.join(ROOT, d))) if name.endswith(".cpp")]
ESTIMATORS = {
    "best run median": lambda r: r["original_ns"] / r["rewrite_ns"],  # what verify.check uses today
    "pooled median": lambda r: r["timing"]["original"]["median_ns"] / r["timing"]["rewrite"]["median_ns"],
}


def spread(ratio):
    """Return how far a ratio is from 1 in either direction (1.2 and 1/1.2 both give 1.2)."""
    return max(ratio, 1 / ratio)


def band(spreads, q=95):
    """Return the q-th percentile (nearest rank) and the max of a list of spreads."""
    return verify.percentile(spreads, q), max(spreads)


def one_trial(code):
    """Check code against itself; return {estimator: ratio, per-run medians}, or None if it didn't PASS with a time."""
    r = verify.check(code, code)
    if r["verdict"] != "PASS" or not r["speedup"]:
        return None
    return {name: f(r) for name, f in ESTIMATORS.items()} | {"min_call_ns": min(r["original"]["samples"]),
                                                             "original_runs": r["original"]["times"],
                                                             "rewrite_runs": r["rewrite"]["times"]}  # per-run medians


def run(trials, snippets):
    """Run the A/A trials for each snippet; return {snippet: [trial dicts]}."""
    out = {}
    for path in snippets:
        with open(os.path.join(ROOT, path), encoding="utf-8") as f:
            code = f.read()
        out[path] = []
        for t in range(trials):
            res = one_trial(code)
            if res:
                out[path].append(res)
            print(f"  {path} trial {t + 1}/{trials}: " +
                  (", ".join(f"{k} {v:.3f}" for k, v in res.items() if k in ESTIMATORS) if res else "no time"),
                  flush=True)
    return out


def report(results):
    """Return the text table: per snippet and overall, each estimator's p95 and max spread."""
    lines = [f"{'snippet':40} {'estimator':16} {'n':>3} {'p95':>7} {'max':>7}"]
    pooled = {name: [] for name in ESTIMATORS}
    for path, rows in results.items():
        for name in ESTIMATORS:
            s = [spread(r[name]) for r in rows]
            pooled[name] += s
            if s:
                p95, mx = band(s)
                lines.append(f"{path:40} {name:16} {len(s):>3} {p95:>7.3f} {mx:>7.3f}")
    for name, s in pooled.items():
        if s:
            p95, mx = band(s)
            lines.append(f"{'ALL':40} {name:16} {len(s):>3} {p95:>7.3f} {mx:>7.3f}")
    calls = [r["min_call_ns"] for rows in results.values() for r in rows]
    if calls:
        lines.append(f"fastest timed call: {min(calls):.0f} ns = {min(calls) / 100:.0f} ticks of a 100 ns clock "
                     f"(resolution error <= {100 / min(calls) * 100:.2f}%)")
    runs = [r for rows in results.values() for r in rows if "original_runs" in r]
    if runs:
        claimed = sum(verify.separation(r["original_runs"], r["rewrite_runs"]) != "same" for r in runs)
        lines.append(f"verify.separation claims a difference in {claimed}/{len(runs)} identical-code trials")
    return "\n".join(lines)


def main():
    """Parse arguments, run the trials and print (and optionally save) the noise report."""
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--trials", type=int, default=20)
    p.add_argument("--pin", type=int, default=None, help="pin timed runs to this CPU core (HOTPATH_PIN_CORE)")
    p.add_argument("--json", default=None, help="save the raw ratios here")
    p.add_argument("--evals", action="store_true", help="use every tuning and held-out snippet, not the 3 examples")
    args = p.parse_args()
    if args.pin is not None:
        os.environ["HOTPATH_PIN_CORE"] = str(args.pin)
    print(f"A/A noise: {args.trials} trials per snippet, pinned core {verify.pin_core()}, "
          f"sanitizers {'on' if verify.SANITIZE else 'off'}", flush=True)
    results = run(args.trials, eval_snippets() if args.evals else SNIPPETS)
    print(report(results))
    if args.json:
        try:
            with open(args.json, "w", encoding="utf-8") as f:
                json.dump({"pinned_core": verify.pin_core(), "trials": args.trials, "results": results}, f, indent=1)
        except OSError as e:
            sys.exit(f"Error: couldn't write {args.json}: {e}")
    return 0 if any(results.values()) else 1  # snippets too fast to time give no ratio, which is expected


if __name__ == "__main__":
    sys.exit(main())
