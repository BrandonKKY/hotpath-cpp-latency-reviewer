"""Command-line gate for pre-commit and CI: run only the deterministic detectors on C++ files, never the model."""

import argparse
import json
import os
import sys
from collections import Counter

from reviewer import detector_findings
from schema import CATALOG

EXIT_CLEAN, EXIT_NEW_FINDINGS, EXIT_ERROR = 0, 1, 2
BASELINE_VERSION = 1


class CliError(Exception):
    """Raised for a usage or read/write problem; the message is a sentence the user can act on."""


def display_path(path):
    """Return path relative to the current folder with forward slashes, so a baseline works on Windows and Linux."""
    try:
        path = os.path.relpath(path)
    except ValueError:  # on another drive than the current folder (Windows)
        path = os.path.abspath(path)
    return path.replace(os.sep, "/")


def read_text(path):
    """Return the text of a file, or raise CliError saying why it can't be read."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError as e:
        raise CliError(f"can't read {path}: {e.strerror or e}") from None


def check_file(path):
    """Return the detector findings for one C++ file as [{"file", "line", "pattern_id", "evidence"}]."""
    code = read_text(path)
    name = display_path(path)
    # The same detectors and filters (grounding + keyword gate) the reviewer uses; no model findings to dedupe.
    return [{"file": name, "line": f["line"], "pattern_id": f["pattern_id"], "evidence": f["evidence"]}
            for f in detector_findings(code, [])]


def key(finding):
    """Return the baseline key of a finding: file, pattern and the stripped line text (not the line number)."""
    return (finding["file"], finding["pattern_id"], finding["evidence"])  # evidence is the stripped line


def load_baseline(path):
    """Return the accepted findings in a baseline file as a Counter of keys, or raise CliError."""
    try:
        data = json.loads(read_text(path))
        return Counter((f["file"], f["pattern_id"], f["text"]) for f in data["findings"])
    except (ValueError, KeyError, TypeError):
        raise CliError(f"{path} isn't a HotPath baseline (expected {{\"findings\": [{{file, pattern_id, text}}]}}); "
                       "make a new one with --write-baseline") from None


def write_json(path, data):
    """Write data to path as indented JSON, or raise CliError saying why it couldn't."""
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    except OSError as e:
        raise CliError(f"can't write {path}: {e.strerror or e}") from None


def baseline_data(findings):
    """Return the JSON for a baseline that accepts every finding given."""
    rows = [{"file": f, "pattern_id": p, "text": t} for f, p, t in sorted(key(x) for x in findings)]
    return {"version": BASELINE_VERSION, "findings": rows}


def new_findings(findings, baseline):
    """Return the findings the baseline doesn't cover; each accepted entry covers one finding with its key."""
    left = Counter(baseline)
    fresh = []
    for f in findings:
        if left[key(f)] > 0:
            left[key(f)] -= 1
        else:
            fresh.append(f)
    return fresh


def sarif_data(findings):
    """Return a SARIF 2.1.0 log of the findings, with one rule per catalog pattern."""
    names = {p["id"]: p["name"] for p in CATALOG}
    rules = [{"id": p["id"], "name": p["name"], "shortDescription": {"text": p["problem"]}} for p in CATALOG]
    results = [{"ruleId": f["pattern_id"], "level": "warning",
                "message": {"text": f"{names.get(f['pattern_id'], f['pattern_id'])}: {f['evidence']}"},
                "locations": [{"physicalLocation": {"artifactLocation": {"uri": f["file"]},
                                                    "region": {"startLine": f["line"]}}}]} for f in findings]
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "HotPath", "rules": rules}}, "results": results}]}


def parse_args(argv):
    """Parse the command line; argparse prints usage and exits with 2 on a mistake."""
    parser = argparse.ArgumentParser(prog="hotpath_cli.py",
                                     description="Check C++ files with HotPath's deterministic detectors (no model).")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="report detector findings; exit 1 if any aren't in the baseline")
    check.add_argument("files", nargs="+", metavar="FILE", help="C++ files to check")
    check.add_argument("--baseline", metavar="PATH", help="JSON file of accepted findings to leave out")
    check.add_argument("--sarif", metavar="PATH", help="also write the new findings as SARIF 2.1.0")
    check.add_argument("--write-baseline", metavar="PATH", help="write every current finding to PATH as accepted")
    return parser.parse_args(argv)


def run_check(args):
    """Check the files, print one line per new finding, write the optional outputs; return the exit code."""
    findings = [f for path in args.files for f in check_file(path)]
    if args.write_baseline:
        write_json(args.write_baseline, baseline_data(findings))
        print(f"hotpath: wrote {len(findings)} accepted finding(s) to {args.write_baseline}", file=sys.stderr)
        return EXIT_CLEAN
    baseline = load_baseline(args.baseline) if args.baseline else Counter()
    fresh = new_findings(findings, baseline)
    for f in fresh:
        print(f"{f['file']}:{f['line']}: {f['pattern_id']}: {f['evidence']}")
    if args.sarif:
        write_json(args.sarif, sarif_data(fresh))
    known = len(findings) - len(fresh)
    print(f"hotpath: {len(fresh)} new finding(s), {known} in the baseline, {len(args.files)} file(s)", file=sys.stderr)
    return EXIT_NEW_FINDINGS if fresh else EXIT_CLEAN


def main(argv=None):
    """Run the CLI and return its exit code: 0 clean, 1 new findings, 2 usage or read error (never a traceback)."""
    for stream in (sys.stdout, sys.stderr):  # a non-ASCII source line can't crash a cp1252 Windows console
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = parse_args(argv)
    try:
        return run_check(args)
    except CliError as e:
        print(f"hotpath: error: {e}", file=sys.stderr)
    except Exception as e:  # last resort: a gate must fail with a message, not a traceback
        print(f"hotpath: error: unexpected {type(e).__name__}: {e}", file=sys.stderr)
    return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
