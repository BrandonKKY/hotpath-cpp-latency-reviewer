"""Evals: score the reviewer on labelled snippets (precision/recall per pattern) and its rewrites (PASS and faster)."""

import argparse
import hashlib
import json
import math
import os
import random
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # so `python evals/run.py` can import the app's modules

import providers  # noqa: E402
import cassettes  # noqa: E402
import verify  # noqa: E402
import versions  # noqa: E402
from providers import ProviderError, ollama_ask  # noqa: E402
from agent import best_of  # noqa: E402
from detectors import as_findings, detect  # noqa: E402
from reviewer import drop_reason, review_code  # noqa: E402
from schema import CATALOG_IDS  # noqa: E402

SNIPPETS_DIR = os.path.join(ROOT, "evals", "snippets")
LABELS_PATH = os.path.join(ROOT, "evals", "labels.json")
LOCKBOX_DIR = os.path.join(ROOT, "evals", "lockbox")
SETS = {  # name -> (snippets folder, labels file); heldout confirms a change; lockbox is scored once, at the very end
    "tuning": (SNIPPETS_DIR, LABELS_PATH),
    "heldout": (os.path.join(ROOT, "evals", "heldout", "snippets"), os.path.join(ROOT, "evals", "heldout", "labels.json")),
    "lockbox": (os.path.join(LOCKBOX_DIR, "snippets"), os.path.join(LOCKBOX_DIR, "labels.json")),
}
EVIDENCE_DIR = os.path.join(ROOT, "evidence")
LINE_SLACK = 1  # a finding may cite the labelled line or the one next to it (same as the grounding check)


class LabelError(Exception):
    """Raised when the labels and the snippets disagree; the message names the snippet and the label."""


def anchor_lines(code, anchors, where):
    """Return the 1-based line number of each anchor text in code; raise LabelError unless each is on exactly one line."""
    lines = code.splitlines()
    found = []
    for anchor in anchors:
        hits = [i + 1 for i, line in enumerate(lines) if anchor in line]
        if len(hits) != 1:
            raise LabelError(f"{where}: {anchor!r} is on {len(hits)} lines of the snippet, expected exactly 1.")
        found.append(hits[0])
    return found


def load_cases(snippets_dir=SNIPPETS_DIR, labels_path=LABELS_PATH):
    """Read every snippet with its labels resolved to line numbers; raise LabelError if labels and files disagree."""
    try:
        with open(labels_path, encoding="utf-8") as f:
            labels = {k: v for k, v in json.load(f).items() if not k.startswith("_")}
        names = {n[:-4] for n in os.listdir(snippets_dir) if n.endswith(".cpp")}
    except (OSError, ValueError) as e:
        raise LabelError(f"Couldn't read the eval set: {e}") from e
    if names != set(labels):
        raise LabelError(f"Snippets without labels: {sorted(names - set(labels))}; "
                         f"labels without snippets: {sorted(set(labels) - names)}.")
    for name, entry in labels.items():  # a typo here would crash with a KeyError or silently mislabel
        if not (isinstance(entry, dict) and set(entry) == {"expect", "allow"}
                and all(isinstance(entry[k], dict) for k in entry)):
            raise LabelError(f"{name}: each label needs exactly an \"expect\" and an \"allow\" object.")
        for kind in entry:
            for pattern_id, anchors in entry[kind].items():
                if not (isinstance(anchors, list) and anchors and all(isinstance(a, str) and a for a in anchors)):
                    raise LabelError(f"{name} {kind} {pattern_id}: anchors must be a non-empty list of text.")
    cases = []
    for name in sorted(labels):
        with open(os.path.join(snippets_dir, name + ".cpp"), encoding="utf-8") as f:
            case = {"name": name, "code": f.read()}
        for kind in ("expect", "allow"):
            case[kind] = {}
            for pattern_id, anchors in labels[name][kind].items():
                if pattern_id not in CATALOG_IDS:
                    raise LabelError(f"{name}: {kind} uses {pattern_id!r}, which isn't in catalog.json.")
                case[kind][pattern_id] = anchor_lines(case["code"], anchors, f"{name} {kind} {pattern_id}")
        cases.append(case)
    return cases


def set_digest(folder):
    """Return the sha256 of a set's labels.json and snippets/*.cpp (sorted, CRLF read as LF so checkouts agree)."""
    h = hashlib.sha256()
    snippets = os.path.join(folder, "snippets")
    paths = ["labels.json"] + sorted("snippets/" + n for n in os.listdir(snippets) if n.endswith(".cpp"))
    for rel in paths:
        with open(os.path.join(folder, rel), "rb") as f:
            h.update(rel.encode() + b"\0" + f.read().replace(b"\r\n", b"\n") + b"\0")
    return h.hexdigest()


def lockbox_problem(folder=LOCKBOX_DIR):
    """Return why the lockbox can't be scored (missing LOCK or files changed since it), or "" if it is intact."""
    try:
        with open(os.path.join(folder, "LOCK"), encoding="utf-8") as f:
            locked = f.read().split()[0]
        current = set_digest(folder)
    except (OSError, IndexError) as e:
        return f"couldn't read the lockbox or its LOCK file ({e})"
    return "" if current == locked else f"its files changed since the LOCK was written (now {current[:12]}, locked {locked[:12]})"


def git_commit():
    """Return the short hash of HEAD, or "nogit" if git can't say (used to name the final lockbox report)."""
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        return out.stdout.strip() or "nogit"
    except (OSError, subprocess.SubprocessError):
        return "nogit"


def near(line, lines):
    """Return True if line is within LINE_SLACK of any of the labelled lines."""
    return any(abs(line - labelled) <= LINE_SLACK for labelled in lines)


def score_findings(case, findings):
    """Mark each finding tp/fp/allowed and each expected pattern that no finding hit fn; return [(pattern_id, outcome, line)]."""
    marks, hit = [], set()
    for f in findings:
        pid, line = f["pattern_id"], f["line"]
        if pid in case["expect"] and near(line, case["expect"][pid]):
            if pid not in hit:  # one expected issue counts once, however many findings point at it
                marks.append((pid, "tp", line))
            hit.add(pid)
        elif pid in case["allow"] and near(line, case["allow"][pid]):
            marks.append((pid, "allowed", line))
        else:
            marks.append((pid, "fp", line))  # wrong id, or right id on a line without that issue
    marks += [(pid, "fn", None) for pid in case["expect"] if pid not in hit]
    return marks


def rewrite_outcome(result):
    """Classify one verify.check result: faster / same / slower (all PASS), fail, or error (no comparison made)."""
    if result["verdict"] == "FAIL":
        return "fail"
    if result["verdict"] != "PASS":
        return "error"
    if result["speedup"] is None or result["within_noise"]:
        return "same"  # too fast to time, or inside the noise band
    return "faster" if result["speedup"] > 1 else "slower"


def failure_kind(result):
    """Say why a FAILed rewrite failed: its build/run status (compile_error, crashed, ...) or the input it got wrong."""
    status = result.get("rewrite", {}).get("status", "")
    if status != "ran":
        return status or "unknown"
    if result.get("first_diff") == "timing run":  # either version's output changed between runs: not a wrong answer
        return "output changed between runs"
    return f"wrong output on {result['first_diff']}" if result.get("first_diff") else "unknown"


def evaluate_case(case, ask_fn, check_fn, rewrites):
    """Review one snippet (and check its rewrite if asked); return its row for the report; never raises."""
    row = {"name": case["name"], "issues": bool(case["expect"]), "error": "", "dropped": [], "marks": [],
           "rewrite": "none", "speedup": None, "fail_kind": "", "check_message": "", "seconds": 0.0}
    start = time.perf_counter()
    try:
        out = review_code(case["code"], ask_fn)
    except ProviderError as e:
        row.update(error=str(e), marks=score_findings(case, []), seconds=time.perf_counter() - start)
        return row
    row["seconds"] = time.perf_counter() - start  # review time only, so models can be compared
    review = out["review"]
    # Which check dropped each finding: "keyword gate" or "evidence" (quote not on the cited line)
    row.update(dropped=["keyword gate" if f["dropped_because"].startswith("keyword gate") else "evidence"
                        for f in out["dropped"]], marks=score_findings(case, review["findings"]))
    if rewrites and review["status"] == "ok" and review["rewritten_code"].strip():
        picked = best_of(case["code"], review["rewritten_code"], ask_fn, check_fn)  # as Optimize round 1
        result = picked["result"]
        row.update(rewrite=rewrite_outcome(result), speedup=result["speedup"], check_message=result["message"],
                   rewrites_checked=picked["checked"])
        if row["rewrite"] == "fail":
            row["fail_kind"] = failure_kind(result)
    return row


def evaluate_detectors(case):
    """Score the detector findings alone on one snippet (no model call, no rewrite); return its row for the report."""
    start = time.perf_counter()
    candidates = as_findings(detect(case["code"]))
    reasons = [drop_reason(f, case["code"]) for f in candidates]  # the same gates the model's findings pass
    kept = [f for f, why in zip(candidates, reasons) if not why]
    return {"name": case["name"], "issues": bool(case["expect"]), "error": "", "marks": score_findings(case, kept),
            "dropped": ["keyword gate" if why.startswith("keyword gate") else "evidence" for why in reasons if why],
            "rewrite": "none", "speedup": None, "fail_kind": "", "check_message": "",
            "seconds": time.perf_counter() - start}


def tally(rows):
    """Count tp/fp/fn per pattern over all rows; return {pattern_id: {"tp", "fp", "fn"}} with only patterns seen."""
    counts = {}
    for row in rows:
        for pid, outcome, _ in row["marks"]:
            if outcome != "allowed":
                counts.setdefault(pid, {"tp": 0, "fp": 0, "fn": 0})[outcome] += 1
    return counts


BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20261217  # fixed, so the same rows always give the same interval


def totals(rows):
    """Sum tp/fp/fn over every pattern of the rows; return {"tp", "fp", "fn"}."""
    out = {"tp": 0, "fp": 0, "fn": 0}
    for c in tally(rows).values():
        for k in out:
            out[k] += c[k]
    return out


def bootstrap_by_snippet(rows, resamples=BOOTSTRAP_RESAMPLES, seed=BOOTSTRAP_SEED):
    """Return 95% percentile intervals {"precision", "recall"} from resampling whole snippets (findings in one
    snippet aren't independent, so Wilson over findings is too narrow); a value is None if no resample defines it."""
    rng = random.Random(seed)
    per_row = [totals([r]) for r in rows]
    values = {"precision": [], "recall": []}
    for _ in range(resamples if rows else 0):
        t = {"tp": 0, "fp": 0, "fn": 0}
        for c in rng.choices(per_row, k=len(per_row)):
            for k in t:
                t[k] += c[k]
        if t["tp"] + t["fp"]:  # a resample with no findings has no precision; it is skipped, not counted as 0
            values["precision"].append(t["tp"] / (t["tp"] + t["fp"]))
        if t["tp"] + t["fn"]:
            values["recall"].append(t["tp"] / (t["tp"] + t["fn"]))
    out = {}
    for name, v in values.items():
        v.sort()
        out[name] = (v[int(0.025 * (len(v) - 1))], v[int(0.975 * (len(v) - 1))]) if v else None
    return out


def failure_line(message):
    """Return the line of a check message that says what went wrong: g++'s first "error:" line if there is one."""
    lines = message.splitlines() or [""]
    first_error = next((line.strip() for line in lines if "error:" in line), None)
    return f"{lines[0].split(':')[0]}: {first_error}" if first_error else lines[0]


def ratio(part, whole):
    """Return part/whole as a percentage string, or '-' when whole is 0."""
    return f"{100 * part / whole:5.1f}%" if whole else "    -"


def span(ci):
    """Return an interval (low, high) of fractions as '[68-88]' percent, or '-' when there is none."""
    return f"[{100 * ci[0]:3.0f}-{100 * ci[1]:3.0f}]" if ci else "-"


Z95 = 1.959963984540054  # two-sided 95% normal quantile


def wilson(k, n, z=Z95):
    """Return the Wilson score 95% interval (low, high) for k successes in n trials, or None when n is 0."""
    if n == 0:
        return None
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def ratio_ci(part, whole):
    """Return part/whole as a percentage with its Wilson 95% interval, e.g. ' 80.0% [68-88]', or '-' when whole is 0."""
    ci = wilson(part, whole)
    return f"{ratio(part, whole)} {span(ci)}" if ci else f"{ratio(part, whole)}          "


def format_report(rows, model, rewrites):
    """Turn the rows into the text table: per snippet, per pattern (precision/recall), clean snippets and rewrites."""
    out = [f"model {model}: {len(rows)} snippets ({sum(r['issues'] for r in rows)} with issues, "
           f"{sum(not r['issues'] for r in rows)} clean). A finding is right if its id is labelled and its line "
           f"is within {LINE_SLACK} of the labelled line.", "", "Per snippet:"]
    for r in rows:
        marks = ", ".join(f"{o.upper()} {pid}" + (f"@{line}" if line else "") for pid, o, line in r["marks"]) or "no findings"
        extra = f" | ERROR {r['error']}" if r["error"] else ""
        if r["dropped"]:
            extra += " | dropped: " + ", ".join(f"{r['dropped'].count(k)} by {k}" for k in sorted(set(r["dropped"])))
        if rewrites:
            extra += f" | rewrite {r['rewrite']}" + (f" {r['speedup']:.2f}x" if r["speedup"] else "")
            extra += f" ({r['fail_kind']})" if r["fail_kind"] else ""
        out.append(f"  {r['name']:28} {r['seconds']:5.1f} s  {marks}{extra}")
    counts = tally(rows)
    out += ["", "Per pattern (Wilson 95% interval in brackets):",
            f"  {'pattern':26} {'TP':>3} {'FP':>3} {'FN':>3}  {'precision':16}  recall"]
    total = {"tp": 0, "fp": 0, "fn": 0}
    for pid in sorted(counts):
        c = counts[pid]
        for k in total:
            total[k] += c[k]
        out.append(f"  {pid:26} {c['tp']:3} {c['fp']:3} {c['fn']:3}  {ratio_ci(c['tp'], c['tp'] + c['fp'])}  "
                   f"{ratio_ci(c['tp'], c['tp'] + c['fn'])}")
    out.append(f"  {'ALL':26} {total['tp']:3} {total['fp']:3} {total['fn']:3}  "
               f"{ratio_ci(total['tp'], total['tp'] + total['fp'])}  {ratio_ci(total['tp'], total['tp'] + total['fn'])}")
    boot = bootstrap_by_snippet(rows)
    out.append(f"  ALL, resampling whole snippets ({BOOTSTRAP_RESAMPLES}x): precision {span(boot['precision'])}  "
               f"recall {span(boot['recall'])}")
    clean_fp = sum(o == "fp" for r in rows if not r["issues"] for _, o, _ in r["marks"])
    out += ["", f"Clean snippets: {clean_fp} finding(s), all false positives."]
    if rewrites:
        issue_rows = [r for r in rows if r["issues"]]
        n = len(issue_rows)
        kinds = {k: sum(r["rewrite"] == k for r in issue_rows) for k in ("faster", "same", "slower", "fail", "error", "none")}
        faster = [r["speedup"] for r in issue_rows if r["rewrite"] == "faster"]
        geo = math.exp(sum(math.log(s) for s in faster) / len(faster)) if faster else None
        out += ["", f"Rewrites on the {n} snippets with issues: " + ", ".join(f"{v} {k}" for k, v in kinds.items()),
                f"  PASS: {ratio(kinds['faster'] + kinds['same'] + kinds['slower'], n)}   "
                f"PASS and faster (beyond the {verify.NOISE_BAND}x noise band): {ratio(kinds['faster'], n)}   "
                f"geometric mean speed-up of those: " + (f"{geo:.2f}x" if geo else "-")]
        fails = [r for r in issue_rows if r["rewrite"] == "fail"]
        if fails:
            kinds = {}
            for r in fails:
                kind = r["fail_kind"].split(" on ")[0]  # "wrong output on n=7" and "... on n=1" are one kind
                kinds[kind] = kinds.get(kind, 0) + 1
            out.append("  Why rewrites failed: " + ", ".join(f"{v} {k}" for k, v in sorted(kinds.items())))
            out += [f"    {r['name']}: {failure_line(r['check_message'])[:160]}" for r in fails]
    secs = [r["seconds"] for r in rows]
    out += ["", f"Seconds per review: mean {sum(secs) / len(secs):.1f}, max {max(secs):.1f}"]
    return "\n".join(out)


def save_rows(path, rows, set_name, model, pins=None):
    """Write the rows with the set, model and version pins to path as JSON; return False (after one clear line) if it can't."""
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"set": set_name, "model": model, "versions": pins or {}, "rows": rows}, f, indent=1)
        return True
    except (OSError, TypeError) as e:
        print(f"Error: couldn't save the rows to {path} ({e}).")
        return False


def load_rows(path):
    """Read a file written by save_rows; return its dict with each mark as a (pattern_id, outcome, line) tuple."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for row in data["rows"]:
        row["marks"] = [tuple(m) for m in row["marks"]]
    return data


def main(argv=None, ask_fn=ollama_ask, check_fn=verify.check):
    """Parse the command line, run the evals and print the report; return the exit code."""
    parser = argparse.ArgumentParser(description="Score HotPath's reviewer on the labelled eval snippets.")
    parser.add_argument("--model", default=providers.OLLAMA_MODEL, help="Ollama model (default: OLLAMA_MODEL from .env)")
    parser.add_argument("--no-rewrites", action="store_true", help="score findings only, skip checking the rewrites")
    parser.add_argument("--only", nargs="*", default=None, help="snippet names to run (default: all)")
    parser.add_argument("--set", choices=sorted(SETS), default="tuning", help="which labelled set to score")
    parser.add_argument("--json", metavar="PATH", help="also save the rows (per snippet marks) as JSON, for evals/compare.py")
    parser.add_argument("--final", action="store_true",
                        help="required for --set lockbox: the one final, blind run (report saved to evidence/)")
    parser.add_argument("--detectors-only", action="store_true",
                        help="score the deterministic detectors alone: no model call, no rewrite checks")
    tape = parser.add_mutually_exclusive_group()
    tape.add_argument("--record", metavar="DIR", help="save every model answer under DIR (cassettes) while running")
    tape.add_argument("--replay", metavar="DIR", help="answer from the cassettes in DIR; never call the model")
    args = parser.parse_args(argv)
    providers.OLLAMA_MODEL = args.model  # ollama_ask (and the cassette key) read this global on every call
    if args.set == "lockbox" and args.detectors_only:
        print("Error: the lockbox is scored once, by the full reviewer; --detectors-only runs on tuning or heldout.")
        return 1
    if args.record or args.replay:
        ask_fn = cassettes.wrap(ask_fn, args.record or args.replay, "record" if args.record else "replay")
    if args.set == "lockbox":
        if not args.final:
            print("Error: the lockbox is scored once, after all the work is done. Use --set tuning or heldout; "
                  "for the final run add --final.")
            return 1
        problem = lockbox_problem()
        if problem:
            print(f"Error: refusing to score the lockbox: {problem}.")
            return 1
        if args.only:
            print("Error: the final lockbox run scores every snippet; drop --only.")
            return 1
    try:
        cases = load_cases(*SETS[args.set])
    except LabelError as e:
        print("Error:", e)
        return 1
    if args.only:
        cases = [c for c in cases if c["name"] in args.only]
        if not cases:
            print("Error: --only matched no snippet. Names are the files in evals/snippets without .cpp.")
            return 1
    rewrites = not (args.no_rewrites or args.detectors_only)
    model = "detectors-only" if args.detectors_only else args.model
    rows = []
    for case in cases:
        if args.detectors_only:
            rows.append(evaluate_detectors(case))
            continue
        rows.append(evaluate_case(case, ask_fn, check_fn, rewrites))
        print(f"  done {case['name']} ({rows[-1]['seconds']:.1f} s)", file=sys.stderr, flush=True)
    report = f"set: {args.set}\n" + format_report(rows, model, rewrites)
    print(report)
    pins = versions.collect(model, args.replay or "")
    if args.json and not save_rows(args.json, rows, args.set, model, pins):
        return 1
    if args.set == "lockbox":
        path = os.path.join(EVIDENCE_DIR, f"lockbox-{git_commit()}.txt")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(report + "\n")
            print(f"Saved the final lockbox report to {path}")
        except OSError as e:
            print(f"Error: couldn't save the lockbox report ({e}); copy it from above.")
            return 1
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # model text may hold characters cp1252 can't print
    sys.exit(main())
