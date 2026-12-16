"""Evals: score the reviewer on labelled snippets (precision/recall per pattern) and its rewrites (PASS and faster)."""

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # so `python evals/run.py` can import the app's modules

from schema import CATALOG_IDS  # noqa: E402

SNIPPETS_DIR = os.path.join(ROOT, "evals", "snippets")
LABELS_PATH = os.path.join(ROOT, "evals", "labels.json")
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
