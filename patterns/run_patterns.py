"""run_patterns.py: compiles every pNN_*.cpp with g++ -O2, runs it, and writes results.md.

Usage:  python run_patterns.py            (all patterns)
        python run_patterns.py p05 p09    (only the named ones)
Works on Windows (MinGW g++) and Linux.
"""
import pathlib
import platform
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
BUILD = HERE / "build"
EXE = ".exe" if sys.platform.startswith("win") else ""
CXXFLAGS = ["-O2", "-std=c++20", "-pthread"]


def compile_one(src: pathlib.Path) -> tuple[pathlib.Path | None, str]:
    """Compiles one pattern file and returns (exe path, error text)."""
    out = BUILD / (src.stem + EXE)
    try:
        r = subprocess.run(["g++", *CXXFLAGS, str(src), "-o", str(out)],
                           capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        return None, "g++ not found on PATH. Install a compiler (see README) and open a new terminal."
    except subprocess.TimeoutExpired:
        return None, "compile timed out"
    if r.returncode != 0:
        return None, r.stderr.strip()[:2000]
    return out, ""


def run_one(exe: pathlib.Path) -> tuple[list[str] | None, str]:
    """Runs one benchmark and returns the parsed RESULT fields or an error."""
    try:
        r = subprocess.run([str(exe)], capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        return None, "run timed out"
    for line in r.stdout.splitlines():
        if line.startswith("RESULT|"):
            return line.split("|")[1:], ""
    return None, (r.stderr or r.stdout or f"exit code {r.returncode}").strip()[:2000]


def main() -> int:
    """Compiles and runs the selected patterns, prints a table, and saves results.md."""
    BUILD.mkdir(exist_ok=True)
    wanted = sys.argv[1:]
    sources = sorted(p for p in HERE.glob("p[0-9][0-9]_*.cpp")
                     if not wanted or any(p.name.startswith(w) for w in wanted))
    rows, failures = [], 0
    for src in sources:
        print(f"[{src.stem}] compiling...", flush=True)
        exe, err = compile_one(src)
        if exe is None:
            print(f"  COMPILE ERROR: {err}"); failures += 1; continue
        fields, err = run_one(exe)
        if fields is None:
            print(f"  RUN ERROR: {err}"); failures += 1; continue
        pid, slow, fast, speedup, check = fields
        failures += check != "PASS"
        rows.append((pid, int(slow), int(fast), float(speedup), check))
        print(f"  slow {int(slow):>12,} ns | fast {int(fast):>12,} ns | {float(speedup):5.2f}x | outputs {check}")

    md = [f"# Pattern benchmark results\n",
          f"Machine: {platform.platform()} | {platform.processor() or platform.machine()} | g++ {' '.join(CXXFLAGS)}\n",
          "| Pattern | Slow (ns) | Fast (ns) | Speed-up | Same output |", "|---|---:|---:|---:|---|"]
    md += [f"| {p} | {s:,} | {f:,} | {x:.2f}x | {c} |" for p, s, f, x, c in rows]
    (HERE / "results.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"\nSaved {HERE / 'results.md'} ({len(rows)} patterns, {failures} problems)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
