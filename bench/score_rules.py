"""Score timing decision rules offline: false claims on A/A trials and detections on known-speed-up pairs.

Usage: python bench/score_rules.py AA.json POWER.json   (from bench/aa_noise.py --json and bench/power_pairs.py)
"""
import json
import math
import os
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import verify  # noqa: E402


def ratio(r):
    """Return the best-run-median speed-up of one trial."""
    return min(r["original_runs"]) / min(r["rewrite_runs"])


def band(b):
    """Return a rule that claims a direction when the ratio is outside the fixed band [1/b, b]."""
    return lambda r: "faster" if ratio(r) > b else "slower" if ratio(r) < 1 / b else "same"


RULES = {"band 1.35x (old)": band(1.35), "band 1.75x": band(1.75),
         "separation (new)": lambda r: verify.separation(r["original_runs"], r["rewrite_runs"])}


def main():
    """Print one row per rule: A/A false claims, then detections per power pair."""
    try:
        aa = [r for rs in json.load(open(sys.argv[1]))["results"].values() for r in rs]
        pw = json.load(open(sys.argv[2]))
    except (IndexError, OSError, ValueError, KeyError) as e:
        sys.exit(f"Usage: python bench/score_rules.py AA.json POWER.json ({e})")
    worst = max(max(ratio(r), 1 / ratio(r)) for r in aa)
    n = verify.BENCH_ROUNDS
    print(f"worst identical-code spread (best run medians): {worst:.2f}x over {len(aa)} A/A trials")
    print(f"chance identical code separates with {n} runs each: 2/C({2 * n},{n}) = {100 * 2 / math.comb(2 * n, n):.1f}%")
    print(f"{'rule':18} {'A/A false':>14}  " + "  ".join(f"{k:>7}" for k in pw))
    for name, f in RULES.items():
        fc = sum(f(r) != "same" for r in aa)
        print(f"{name:18} {fc:>3}/{len(aa)} ({100 * fc / len(aa):3.1f}%)  "
              + "  ".join(f"{sum(f(r) == 'faster' for r in rs):>4}/{len(rs):<2}" for rs in pw.values()))
    print("measured speed-up per pair (median of its trials):",
          {k: round(statistics.median(ratio(r) for r in rs), 2) for k, rs in pw.items()})


if __name__ == "__main__":
    main()
