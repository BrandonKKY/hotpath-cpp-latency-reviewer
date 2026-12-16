"""Checks that README.md has the 7 required sections and that what it tells a reader to run is real."""
import ast
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
SECTIONS = ["Problem Statement", "Technology Stack", "Setup Instructions", "Usage Examples",
            "Known Limitations", "Future Improvements"]
PIP_NAME = {"dotenv": "python-dotenv"}  # import name -> requirements.txt name, where they differ


def section(title):
    """Return the text of one '## title' section of the README."""
    match = re.search(rf"^## {re.escape(title)}\n(.*?)(?=^## |\Z)", README, re.M | re.S)
    assert match, f"README has no '## {title}' section"
    return match.group(1)


def test_readme_has_a_title_and_the_six_other_sections_in_order():
    """The rubric's 7 sections: a '# ' title with a description, then the six '## ' sections in order."""
    assert re.match(r"# \S.*\n\n\S", README), "README must start with '# Title' and a description"
    headings = re.findall(r"^## (.+)$", README, re.M)
    assert headings == SECTIONS


def test_setup_steps_are_numbered_without_gaps():
    """Setup Instructions is a numbered list 1, 2, 3 ... so a reader can't skip a step."""
    numbers = [int(n) for n in re.findall(r"^(\d+)\. ", section("Setup Instructions"), re.M)]
    assert numbers == list(range(1, len(numbers) + 1)) and len(numbers) >= 5


def test_enough_usage_examples_limitations_and_improvements():
    """At least 2 usage examples, 2 known limitations and 1 future improvement, as the rubric asks."""
    assert len(re.findall(r"^\*\*\d+\. ", section("Usage Examples"), re.M)) >= 2
    assert len(re.findall(r"^\d+\. ", section("Known Limitations"), re.M)) >= 2
    assert 1 <= len(re.findall(r"^\d+\. ", section("Future Improvements"), re.M)) <= 2


def test_every_file_the_readme_names_exists():
    """Each repo path in backticks or in a 'python x.py' command is a real file or folder."""
    names = set(re.findall(r"`([\w./-]+\.(?:py|cpp|json|md|txt|example))`", README))
    names |= set(re.findall(r"python ([\w/]+\.py)", README))
    names |= set(re.findall(r"(examples/[\w.]+\.cpp)", README))
    names |= {n.rstrip("/") for n in re.findall(r"`((?:knowledge|tests|examples|docs)/)`", README)}
    missing = sorted(n for n in names if not (ROOT / n).exists())
    assert names and not missing, f"README names files that don't exist: {missing}"


def test_requirements_cover_every_third_party_import():
    """Every package imported by the repo's .py files is either stdlib, a repo module, or in requirements.txt."""
    required = {re.split(r"[<>=!~ \[]", line)[0].strip().lower()
                for line in (ROOT / "requirements.txt").read_text().splitlines() if line.strip() and not line.startswith("#")}
    packages = ["tests", "evals"]  # repo folders with .py files: scanned too, and importable as packages
    local = {p.stem for p in ROOT.glob("*.py")} | set(packages)
    missing = set()
    for path in [*ROOT.glob("*.py"), *(p for d in packages for p in (ROOT / d).glob("*.py"))]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                   [node.module] if isinstance(node, ast.ImportFrom) and node.module and node.level == 0 else []
            for mod in mods:
                top = mod.split(".")[0]
                if top not in sys.stdlib_module_names and top not in local:
                    if PIP_NAME.get(top, top).lower() not in required:
                        missing.add(f"{top} ({path.name})")
    assert not missing, f"imported but not in requirements.txt: {sorted(missing)}"


@pytest.mark.skipif(shutil.which("g++") is None, reason="needs g++")
@pytest.mark.parametrize("command, expected", [
    ("python verify.py --bench examples/map_orderbook.cpp examples/map_orderbook_fast.cpp", "PASS: same output"),
    ("python verify.py examples/broken.cpp", "does NOT compile"),
])
def test_readme_verify_examples_give_the_result_it_shows(command, expected):
    """The verify.py commands shown under Usage Examples run and print the verdict the README shows."""
    assert f"> {command}" in section("Usage Examples") and expected in section("Usage Examples")
    out = subprocess.run([sys.executable, *command.split()[1:]], cwd=ROOT, capture_output=True,
                         text=True, encoding="utf-8", errors="replace", timeout=120)
    assert expected in out.stdout, out.stdout + out.stderr
