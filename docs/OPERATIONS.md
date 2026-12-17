# Operations

## Pre-commit and CI

`hotpath_cli.py check` runs only HotPath's deterministic detectors (`detectors.py`) with the same evidence and
keyword checks the reviewer applies (`reviewer.detector_findings`). It never calls the model: model findings are
advisory and stay in the app. Output is one line per finding, `file:line: pattern_id: evidence`.

| Exit code | Meaning |
|---|---|
| 0 | no findings beyond the baseline |
| 1 | new findings (printed) |
| 2 | usage error, or a file or baseline that can't be read |

```
python hotpath_cli.py check src/book.cpp src/parser.cpp
python hotpath_cli.py check src/*.cpp --baseline .hotpath-baseline.json --sarif hotpath.sarif
```

### Add the hook

The hook is defined in `.pre-commit-hooks.yaml` as `hotpath-check` (`types: [c++]`). It uses
`language: system`, so it runs `python hotpath_cli.py check` from the repository root with the Python on
PATH, which needs `pip install -r requirements.txt`. HotPath is not a pip package yet, so a
`repo: https://...` reference from another repository won't find `hotpath_cli.py`; use a local hook instead.

In this repository, `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: local
    hooks:
      - id: hotpath-check
        name: HotPath latency detectors
        entry: python hotpath_cli.py check --baseline .hotpath-baseline.json
        language: system
        types: [c++]
```

In a team repository that vendors HotPath (for example as a submodule in `tools/hotpath`), point `entry` at it:
`entry: python tools/hotpath/hotpath_cli.py check --baseline .hotpath-baseline.json`.

Then `pip install pre-commit`, `pre-commit install`, and `pre-commit run --all-files` once to see the current state.

### Baseline: accept the findings you already have

A baseline is a JSON file of accepted findings. Each entry is keyed by file, pattern id and the stripped text of
the line, not the line number, so edits above a finding don't break it. One entry covers one finding: pasting the
same bad line a second time is reported as new.

Create it (exits 0 and records every current finding as accepted):

```
python hotpath_cli.py check src/*.cpp --write-baseline .hotpath-baseline.json
git add .hotpath-baseline.json
```

Update it after you fix findings or decide to accept new ones: run the same command again and review the diff of
`.hotpath-baseline.json` in the pull request, since every added line is a finding someone chose to accept.
Run it from the repository root both times: file paths are stored relative to the current folder.

### CI

`.github/workflows/ci.yml` runs on push and pull_request:

- **tests**: `windows-latest`, Python 3.12, g++ from MSYS2 UCRT64, `HOTPATH_SANITIZE=0`, `python -m pytest -q`.
  Windows because that is the toolchain the suite was built and run on (MinGW g++, UCRT). The allow-list has
  known the glibc names (`__errno_location`, `__isoc23_strtol`) since gap 2, but the full suite has never run on
  Linux, so a Linux job waits for that run. The runner has no WSL distro, so the ASan/UBSan stage is off there
  and its tests skip; run it locally (README setup step 9).
- **detector evals**: `python evals/run.py --set tuning|heldout --detectors-only --json ...`, then
  `python evals/compare.py --strict evals/baselines/detectors-SET.json ...`. The fixed checks are deterministic,
  so one lost issue or one new false positive against the committed baseline fails the job (exit 2). After a
  detector change that passes the keep rule, refresh the baseline in the same commit.

CI has not run on GitHub yet: it starts when the branch is pushed.
