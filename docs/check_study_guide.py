"""Check docs/STUDY_GUIDE.md against the repo: code references, paths, commits and cited numbers.

Run: python docs/check_study_guide.py   (exit 0 = every claim resolved, 1 = at least one didn't)
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "docs" / "STUDY_GUIDE.md"

CODE_REF = re.compile(r"`([\w/]+\.(?:py|cpp|hpp)):(\w+)`")  # `verify.py:check`
PATH_REF = re.compile(r"`([\w./-]+\.(?:md|py|txt|json|jsonl|cpp|hpp|pdf|toml))`")  # `evidence/x.txt`
COMMIT_REF = re.compile(r"`([0-9a-f]{7})`")
NUMBER = re.compile(r"\d+(?:\.\d+)?(?:%|x\b)|\[\d+-\d+\]")  # 81.2%, 56.16x, [57-93]
SOURCE_PREFIXES = ("evidence/", "docs/IMPROVE_LOOP.md", "README.md")  # files whose numbers are checked


def defines(path, name):
    """Return True if the file defines name as a function, class, constant or (C++) any identifier."""
    text = path.read_text(encoding="utf-8", errors="replace")
    if path.suffix == ".py":
        pattern = rf"^\s*(?:async\s+)?(?:def|class)\s+{name}\b|^{name}\s*[:=]"
        return re.search(pattern, text, re.M) is not None
    return re.search(rf"\b{name}\b", text) is not None


def commit_exists(sha):
    """Return True if git knows the commit."""
    r = subprocess.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"], cwd=ROOT, capture_output=True)
    return r.returncode == 0


def number_forms(token):
    """Return regexes a cited number may appear as in an evidence file ([57-93] is printed as "[ 57- 93]")."""
    if token.startswith("["):
        low, high = token[1:-1].split("-")
        return [rf"\[\s*{low}(?:\.\d+)?%?\s*[-,]\s*{high}(?:\.\d+)?%?\s*\]"]
    return [re.escape(token)]


def check(guide_text):
    """Return (problems, counts) for the guide text."""
    problems, counts = [], {"code refs": 0, "paths": 0, "commits": 0, "numbers": 0}
    for n, line in enumerate(guide_text.splitlines(), start=1):
        for file, name in CODE_REF.findall(line):
            counts["code refs"] += 1
            path = ROOT / file
            if not path.is_file():
                problems.append(f"line {n}: {file} doesn't exist")
            elif not defines(path, name):
                problems.append(f"line {n}: {file} doesn't define {name}")
        cited = []
        for p in PATH_REF.findall(line):
            if "<" in p or "*" in p:
                continue
            counts["paths"] += 1
            if not (ROOT / p).exists():
                problems.append(f"line {n}: path {p} doesn't exist")
            elif p.startswith(SOURCE_PREFIXES):
                cited.append(ROOT / p)
        for sha in COMMIT_REF.findall(line):
            counts["commits"] += 1
            if not commit_exists(sha):
                problems.append(f"line {n}: commit {sha} not found")
        if not cited:
            continue  # numbers are checked only on lines that name their source
        sources = "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in cited)
        for token in NUMBER.findall(line):
            counts["numbers"] += 1
            if not any(re.search(form, sources) for form in number_forms(token)):
                names = ", ".join(p.relative_to(ROOT).as_posix() for p in cited)
                problems.append(f"line {n}: {token} isn't in {names}")
    return problems, counts


def main():
    """Print every unresolved claim and a summary; exit 1 if any claim failed."""
    try:
        text = GUIDE.read_text(encoding="utf-8")
    except OSError as e:
        sys.exit(f"Error: couldn't read {GUIDE}: {e}")
    problems, counts = check(text)
    for p in problems:
        print("FAIL", p)
    summary = ", ".join(f"{v} {k}" for k, v in counts.items())
    print(f"checked {summary}: {len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
