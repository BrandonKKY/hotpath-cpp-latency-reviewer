"""Compare two eval runs on the same snippets, finding by finding (paired), and apply the keep rule's guard.

Usage: python evals/compare.py [--strict] BEFORE.json AFTER.json   (files from `evals/run.py --json`)
--strict allows no lost issue and no new FP: for the detectors, which are deterministic, so any change is real (CI).
Exit 0: the guard holds (at most MAX_BROKEN expected issues lost and MAX_NEW_FP new false positives);
exit 2: it doesn't; exit 1: the files can't be compared.
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from evals.run import load_rows  # noqa: E402

MAX_BROKEN = 1  # keep rule: an expected issue found before and missed after may happen at most once
MAX_NEW_FP = 1  # and at most one false positive that wasn't there before


def mcnemar_p(b, c):
    """Return the exact two-sided McNemar p-value for b changes one way and c the other (binomial, p=1/2)."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def expected_outcomes(rows):
    """Return {(snippet, pattern_id): True if found, False if missed} for every expected issue in the rows."""
    return {(r["name"], pid): outcome == "tp" for r in rows for pid, outcome, _ in r["marks"] if outcome in ("tp", "fn")}


def false_positives(rows):
    """Return the set of (snippet, pattern_id, line) false positives in the rows."""
    return {(r["name"], pid, line) for r in rows for pid, outcome, line in r["marks"] if outcome == "fp"}


def compare(before, after, max_broken=MAX_BROKEN, max_new_fp=MAX_NEW_FP):
    """Pair two runs' rows by snippet; return the discordant counts, examples, McNemar p-values and the guard."""
    exp_b, exp_a = expected_outcomes(before), expected_outcomes(after)
    fixed = sorted(k for k in exp_b if not exp_b[k] and exp_a.get(k))
    broken = sorted(k for k in exp_b if exp_b[k] and not exp_a.get(k))
    fp_b, fp_a = false_positives(before), false_positives(after)
    new_fp, removed_fp = sorted(fp_a - fp_b), sorted(fp_b - fp_a)
    return {"fixed": fixed, "broken": broken, "new_fp": new_fp, "removed_fp": removed_fp,
            "recall_p": mcnemar_p(len(fixed), len(broken)), "fp_p": mcnemar_p(len(removed_fp), len(new_fp)),
            "max_broken": max_broken, "max_new_fp": max_new_fp,
            "guard_ok": len(broken) <= max_broken and len(new_fp) <= max_new_fp}


def format_comparison(result, set_name):
    """Turn a compare() result into the text the keep rule reads."""
    def names(items):
        return ", ".join("/".join(str(x) for x in k) for k in items[:6]) + (" ..." if len(items) > 6 else "")
    lines = [f"set {set_name}, paired by snippet:",
             f"  expected issues: {len(result['fixed'])} newly found, {len(result['broken'])} newly missed "
             f"(exact McNemar p = {result['recall_p']:.3f})",
             f"  false positives: {len(result['removed_fp'])} gone, {len(result['new_fp'])} new "
             f"(exact McNemar p = {result['fp_p']:.3f})"]
    for label, key in (("newly found", "fixed"), ("newly missed", "broken"), ("new FP", "new_fp"), ("FP gone", "removed_fp")):
        if result[key]:
            lines.append(f"    {label}: {names(result[key])}")
    lines.append(f"  guard (newly missed <= {result['max_broken']} and new FP <= {result['max_new_fp']}): "
                 + ("holds" if result["guard_ok"] else "BROKEN"))
    return "\n".join(lines)


def main(argv=None):
    """Compare BEFORE.json with AFTER.json and print the result; return 0, 2 (guard broken) or 1 (error)."""
    argv = sys.argv[1:] if argv is None else list(argv)
    strict = "--strict" in argv
    argv = [a for a in argv if a != "--strict"]
    if len(argv) != 2:
        print("Usage: python evals/compare.py [--strict] BEFORE.json AFTER.json")
        return 1
    try:
        before, after = load_rows(argv[0]), load_rows(argv[1])
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Error: couldn't read the runs ({e}). Make them with `python evals/run.py --json PATH`.")
        return 1
    if before["set"] != after["set"]:
        print(f"Error: the runs score different sets ({before['set']} vs {after['set']}); compare like with like.")
        return 1
    names_b, names_a = {r["name"] for r in before["rows"]}, {r["name"] for r in after["rows"]}
    if names_b != names_a:
        print(f"Error: the runs cover different snippets (only before: {sorted(names_b - names_a)}, "
              f"only after: {sorted(names_a - names_b)}); pairing needs the same ones.")
        return 1
    result = compare(before["rows"], after["rows"], *((0, 0) if strict else ()))
    print(format_comparison(result, before["set"]))
    return 0 if result["guard_ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
