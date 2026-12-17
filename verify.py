"""Check C++ with g++. Step 6: does it compile? (Linking, equivalence and timing come in step 7.)"""

import functools
import json
import math
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

GXX = "g++"
CXX_FLAGS = ["-O2", "-std=c++20", "-pthread", "-fmax-errors=10"]  # same for both runs: -O2 defines __OPTIMIZE__
COMPILE_TIMEOUT_S = 30  # total for both g++ runs
MAX_ERROR_LINES = 30  # one template error can be hundreds of lines; the page shows the first ones
MAX_ERROR_CHARS = 4000  # g++ doesn't shorten a very long source line it quotes
SNIPPET_NAME = "snippet.cpp"
PREPROCESSED_NAME = "snippet.ii"  # the checked text; the compile reads only this, so it can't open other files
PSEUDO_FILES = {SNIPPET_NAME, "<built-in>", "<command-line>"}  # names g++ -E uses for itself
SEARCH_START = "#include <...> search starts here:"  # g++ -v prints its header folders between these two lines
SEARCH_END = "End of search list."
VERBOSE_PREFIXES = ("COMPILER_PATH=", "LIBRARY_PATH=", "COLLECT_GCC_OPTIONS=")  # other -v lines, not errors


def trim_lines(text, max_lines=MAX_ERROR_LINES, max_chars=MAX_ERROR_CHARS):
    """Keep the first max_lines lines (and max_chars characters) of text and say what was cut."""
    lines = text.strip().splitlines()
    kept = "\n".join(lines[:max_lines])
    if len(lines) > max_lines:
        kept += f"\n... {len(lines) - max_lines} more lines"
    if len(kept) > max_chars:
        kept = kept[:max_chars] + "\n... (cut: too long)"
    return kept


def kill_tree(proc):
    """Stop g++ and the cc1plus it started: killing only g++ leaves cc1plus running and the pipes open."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=10)
        else:
            os.killpg(proc.pid, signal.SIGKILL)  # g++ was started in its own process group
    except (OSError, subprocess.SubprocessError):
        proc.kill()  # at least stop g++ itself
    try:
        proc.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        pass  # a child still holds the pipes: stop waiting rather than hang the page


def run_cmd(cmd, cwd, timeout, env=None):
    """Run a program in cwd and return (exit code, stdout, stderr); raises TimeoutExpired after killing its tree."""
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL,  # #include "CON" can't read our console
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace",  # g++ echoes source lines; the cp1252 default crashes on some UTF-8
                            start_new_session=(os.name != "nt"))
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        raise
    return proc.returncode, out, err


def run_gxx(args, cwd, timeout):
    """Run g++ with args in cwd and return (exit code, stdout, stderr); raises TimeoutExpired after killing it."""
    return run_cmd([GXX, *args], cwd, timeout)


def dependency_paths(dep_text):
    """Turn g++ -MD output ('snippet.o: snippet.cpp C:/a\\ b/x.h ...') into a list of file paths."""
    body = dep_text.split(":", 1)[1] if ":" in dep_text else ""  # drop the "snippet.o:" target
    body = re.sub(r"\\\r?\n", " ", body)  # long lists continue with backslash-newline
    return [p.replace("\\ ", " ").replace("$$", "$").replace("\\#", "#") for p in re.findall(r"(?:\\ |\S)+", body)]


def linemarker_files(preprocessed):
    """Return the file names in the '# 12 "file"' lines of g++ -E output (#include and #line both make them)."""
    names = re.findall(r'^#\s*\d+\s+"((?:[^"\\]|\\.)*)"', preprocessed, re.M)
    return {re.sub(r"\\(.)", r"\1", n) for n in names}  # undo the C-string escapes (\\ and \")


def is_inside(path, root):
    """Return True if path is root or a file under it (case-insensitive on Windows)."""
    path, root = os.path.normcase(path), os.path.normcase(root)
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:  # on different drives (D:\x.h vs C:\mingw64)
        return False


def search_dirs(verbose_err):
    """Return the folders g++ -v lists for #include <...>; only the first list counts (later text can come from the code)."""
    if SEARCH_START not in verbose_err:
        return []
    block = verbose_err.split(SEARCH_START, 1)[1].split(SEARCH_END, 1)[0]
    return [os.path.realpath(line.strip()) for line in block.splitlines() if line.strip()]


def preprocess(folder, timeout):
    """Preprocess snippet.cpp into snippet.ii; return (exit code, g++ messages, first outside file used or None)."""
    rc, _, err = run_gxx([*CXX_FLAGS, "-v", "-E", "-MD", "-MF", "deps.d", SNIPPET_NAME, "-o", PREPROCESSED_NAME],
                         folder, timeout)
    allowed = search_dirs(err)  # g++'s own header folders, whatever launcher or layout it is installed with
    used = set()
    for name, parse in (("deps.d", dependency_paths), (PREPROCESSED_NAME, linemarker_files)):
        try:
            with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as f:
                used |= set(parse(f.read()))  # deps.d catches #embed; linemarkers catch #include and #line
        except OSError:
            pass  # g++ writes neither file when a header is missing; its message says why
    for name in sorted(used - PSEUDO_FILES):
        if not any(is_inside(os.path.realpath(os.path.join(folder, name)), d) for d in allowed):
            return rc, "", name  # its messages may quote that file: never shown
    after_list = err.split(SEARCH_END, 1)[1] if SEARCH_END in err else err
    messages = "\n".join(line for line in after_list.splitlines() if not line.startswith(VERBOSE_PREFIXES))
    return rc, messages, None


def build_object(code, folder, deadline):
    """Check and compile code into folder/snippet.o; return (ok, errors). Raises TimeoutExpired or OSError."""
    with open(os.path.join(folder, SNIPPET_NAME), "w", encoding="utf-8", errors="replace") as f:
        f.write(code)  # errors="replace": a lone surrogate like \ud800 can't be encoded
    rc, err, bad = preprocess(folder, max(0.1, deadline - time.perf_counter()))
    if bad:
        return False, (f"Not compiled: the code uses the file {bad}, which isn't a standard header. "
                       "Only standard headers are allowed (g++ would print that file's contents).")
    if rc == 0:  # compile exactly the text that was checked (-c: compile only, no main() here)
        rc, _, err = run_gxx([*CXX_FLAGS, "-c", PREPROCESSED_NAME, "-o", "snippet.o"], folder,
                             max(0.1, deadline - time.perf_counter()))
    if rc != 0:
        return False, trim_lines(err) or f"g++ failed (exit code {rc}) with no message."
    return True, ""


def compile_code(code, timeout=COMPILE_TIMEOUT_S):
    """Compile code with g++ in a temp folder and return {"ok", "errors", "seconds"}; never raises."""
    if not isinstance(code, str) or not code.strip():
        return {"ok": False, "errors": "No code to compile.", "seconds": 0.0}
    if shutil.which(GXX) is None:
        return {"ok": False, "errors": f"{GXX} wasn't found on PATH. Install g++ (WinLibs on Windows) and "
                                       "restart the app.", "seconds": 0.0}
    start = time.perf_counter()
    try:
        with tempfile.TemporaryDirectory(prefix="hotpath_", ignore_cleanup_errors=True) as folder:
            ok, errors = build_object(code, folder, start + timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "errors": f"g++ timed out after {timeout} s and was stopped.",
                "seconds": time.perf_counter() - start}
    except OSError as e:  # temp folder or g++ couldn't be used
        return {"ok": False, "errors": f"Couldn't run g++: {e}", "seconds": time.perf_counter() - start}
    except Exception as e:  # last resort: callers rely on "never raises"
        return {"ok": False, "errors": f"Unexpected error while compiling: {type(e).__name__}: {e}",
                "seconds": time.perf_counter() - start}
    return {"ok": ok, "errors": errors, "seconds": time.perf_counter() - start}


ROOT = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(ROOT, "bench", "template.cpp")  # trusted harness with main(); see its comments
BENCH_INCLUDE = os.path.join(ROOT, "patterns")  # bench.hpp: random_input, median_ns, do_not_optimize
TIME_N = 65536  # timed input size: ~3 ms (map demo) to ~18 ms (stringstream demo) per call on Brandon's PC
REPS = 15  # median of 15 calls per run
FIXED_CASES = ["n=0", "n=1", "n=7", "n=1000", "sorted", "reverse-sorted", "all-equal", "all-max", "duplicates"]
GEN_CASES = 100  # property-based inputs per check: sizes 0..4096 in 10 value profiles, from a new seed each check
GEN_PROFILES = ["uniform", "small values", "near max", "all equal", "sorted", "reverse-sorted", "alternating 0/max",
                "powers of two", "mostly zero", "runs of repeats"]  # bench/template.cpp gen_input, same order
CASE_NAMES = FIXED_CASES + [f"gen-{k}" for k in range(GEN_CASES)] + [f"n={TIME_N}"]  # the harness's inputs, in order
BENCH_ROUNDS = 5  # runs per version, alternating; the best median is kept (best-of-1 was up to 1.29x apart)
# A speed-up is claimed only when every run of one version beat every run of the other (no overlap). For identical
# code that happens by chance 2/C(2n,n) of the time: 0.8% with 5 rounds each, 2.9% with 4. A fixed band can't do
# this: identical code measured up to 1.73x apart on the eval snippets (4.6% beyond 1.35x; evidence/gap3-*.txt).
MIN_CLAIM_ROUNDS = 4
# A slow snippet may fit fewer runs in the budget; then a claim needs every run 3x apart, above the widest spread
# measured on identical code (2.56x, evidence/gap3-rules.txt), so a real 100x fix isn't lost as "within noise".
FEW_RUNS_BAND = 3.0
MIN_TIMED_NS = 10_000  # below 10 us per call the 100 ns clock tick makes a ratio meaningless
RUN_TIMEOUT_S = 60  # total for running both versions; each first (correctness) run gets half
RUN_SIGNATURE = "uint64_t run(const std::vector<uint64_t>& input)"
# Allow-list of outside calls (nm -C -u names, after "vtable for " etc. and "__imp_" are removed). Anything else
# is refused: built from what the demos and a typical hot-path snippet import (evidence/step7-bench-cli.txt).
# No exit(): with it, a global initializer could print the expected lines and leave with code 0 before main().
ALLOWED_PREFIXES = ("std::", "__gnu_cxx::", "__cxxabiv1::", "operator new", "operator delete", "__cxa_", "_Unwind_",
                    "__gxx_personality")
ALLOWED_C = set("""memcpy memmove memset memcmp memchr strlen strcmp strncmp strchr strrchr strstr strcpy strncpy strcat
    strtol strtoll strtoul strtoull strtod strtof atoi atol atoll atof abs labs llabs qsort bsearch malloc calloc realloc
    free abort rand srand __errno_location isdigit isalpha isalnum isspace isupper islower toupper tolower printf puts putchar
    sprintf snprintf vsnprintf vsprintf sscanf fprintf fputs fputc fwrite fflush __acrt_iob_func _errno __stack_chk_fail
    __stack_chk_guard ___chkstk_ms sqrt sqrtf pow powf exp expf exp2 log logf log2 log10 sin cos tan asin acos atan
    atan2 sinh cosh tanh floor floorf ceil ceilf round roundf lround llround trunc fmod fmodf fabs hypot cbrt frexp
    ldexp modf""".split())
ALLOWED_RE = re.compile(r"^__mingw_v?(?:s|sn|f)?(?:printf|scanf)$|^__mingw_strto[dfl]d?$|"
                        r"^__(?:u?(?:div|mod)ti3|(?:popcount|clz|ctz|parity|ffs)[dt]i2|bswap[sd]i2|mul[ot]i[34])$|"
                        # Linux (the sanitizer build in WSL): sanitizer report hooks, glibc's C23 strto* names, and
                        # two symbols g++ references itself (seen on all 42 eval snippets, 17 Dec)
                        r"^__(?:asan|ubsan)_\w+$|^__isoc23_(?:strto\w+|sscanf)$|^_GLOBAL_OFFSET_TABLE_$|"
                        r"^__libc_single_threaded$")
DENIED_STD = ("basic_filebuf", "__basic_file", "fstream", "std::filesystem", "std::thread", "std::jthread")
CRASH_CODES = {0xC0000005: "access violation (bad pointer or index out of range)", 0xC00000FD: "stack overflow",
               0xC0000094: "integer divide by zero", 0xC0000409: "abort() (UCRT fast-fail): usually an uncaught C++ exception (e.g. std::stoi on text that isn't a "
                           "number), or a stack buffer overrun",
               3: "abort(), usually an uncaught C++ exception (e.g. std::stoi on text that isn't a number)"}
BUILD_FAILURES = ("compile_error", "refused", "link_error")


def is_allowed(name):
    """Return True if the snippet may call this outside function (see ALLOWED_* above)."""
    for prefix in ("vtable for ", "VTT for ", "typeinfo name for ", "typeinfo for ", "construction vtable for "):
        name = name.removeprefix(prefix)
    name = name.removeprefix("__imp_")  # a DLL import of the same function
    if name.startswith(ALLOWED_PREFIXES):
        return not any(d in name for d in DENIED_STD)
    return name in ALLOWED_C or bool(ALLOWED_RE.match(name))


def forbidden_imports(folder, timeout):
    """Return the outside functions snippet.o calls that aren't on the allow-list (from nm -C -u)."""
    nm = shutil.which("nm", path=os.path.dirname(shutil.which(GXX))) or shutil.which("nm")
    if nm is None:
        return ["(nm not found next to g++, so the calls can't be checked)"]
    rc, out, _ = run_cmd([nm, "-C", "-u", "snippet.o"], folder, timeout)
    if rc != 0:
        return ["(nm couldn't read the object file, so the calls can't be checked)"]
    # "U name" (undefined) or, on Linux, "w name"/"v name" (weak undefined): the letter isn't part of the name
    names = {re.sub(r"^[UwvV]\s+", "", line.strip()) for line in out.splitlines() if line.strip()}
    return sorted(n for n in names if not is_allowed(n))


@functools.cache
def runtime_dir():
    """Return the folder holding g++'s runtime DLLs (libstdc++-6.dll), found from g++ itself, not from PATH."""
    # A shim (scoop, chocolatey) on PATH isn't where the DLLs are; MinGW puts them in <prefix>/bin, which is
    # ../bin from one of g++'s library folders. (-static isn't an option: objcopy hides symbols libstdc++.a needs.)
    try:
        rc, out, _ = run_gxx(["-print-search-dirs"], ROOT, 10)
    except (OSError, subprocess.TimeoutExpired):
        rc, out = 1, ""
    for line in out.splitlines() if rc == 0 else []:
        if line.startswith("libraries: ="):
            for d in line.removeprefix("libraries: =").split(os.pathsep):
                for candidate in (d, os.path.join(d, "..", "bin")):
                    if os.path.isfile(os.path.join(candidate, "libstdc++-6.dll")):
                        return os.path.normpath(candidate)
    return os.path.dirname(shutil.which(GXX) or "")  # Linux: libstdc++ comes from the system loader instead


def bench_env():
    """Return the minimal environment bench.exe runs with: no API keys or other secrets from .env."""
    env = {"PATH": runtime_dir()}
    if os.name == "nt":
        env["SystemRoot"] = os.environ.get("SystemRoot", r"C:\Windows")
    return env


def crash_reason(rc):
    """Describe a non-zero exit code of the harness in words."""
    code = rc & 0xFFFFFFFF
    if rc < 0:
        return f"killed by signal {-rc}"
    return CRASH_CODES.get(code, f"exit code {code:#x}" if code > 255 else f"exit code {code}")


def expected_lines():
    """Return regexes for exactly the lines the harness prints, in order (START/CASE per input, then TIME)."""
    lines = []
    for name in CASE_NAMES:
        lines += [re.escape(f"START|{name}"), re.escape(f"CASE|{name}|") + r"(\d+)"]
    return lines + [r"TIME\|(\d+)\|(\d+(?:,\d+){%d})" % (REPS - 1)]  # checksum, then exactly REPS call times


def parse_run(rc, out):
    """Check one run's output line by line; return (status, detail, cases, call times in ns, checksum)."""
    lines, cases = out.splitlines(), {}
    for i, pattern in enumerate(expected_lines()):
        if i >= len(lines):  # ended early
            started = CASE_NAMES[i // 2] if i % 2 == 1 else None
            if rc != 0:
                return "crashed", f"Crashed{' on input ' + started if started else ''}: {crash_reason(rc)}.", {}, None, None
            return "tampered", "The program ended early with exit code 0 (did run() call exit()?).", {}, None, None
        m = re.fullmatch(pattern, lines[i])
        if not m:
            return "tampered", f"Unexpected output line {i + 1} (did the code print before main() or write to the " \
                               "harness's output?), so the results can't be trusted.", {}, None, None
        if pattern.startswith("CASE") or "CASE" in pattern:
            cases[CASE_NAMES[i // 2]] = m.group(1)
    if len(lines) != len(expected_lines()) or rc != 0:
        return "tampered", "Extra output or a non-zero exit after the last result line.", {}, None, None
    m = re.fullmatch(expected_lines()[-1], lines[-1])
    return "ran", "", cases, [float(t) for t in m.group(2).split(",")], m.group(1)


def percentile(samples, q):
    """Return the nearest-rank q-th percentile (0-100) of a non-empty list of numbers."""
    ordered = sorted(samples)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def timing_summary(samples):
    """Summarise pooled call times: count, median, p90 and max in ns (p99 needs ~100+ calls, so it isn't claimed)."""
    return {"calls": len(samples), "median_ns": percentile(samples, 50), "p90_ns": percentile(samples, 90),
            "max_ns": max(samples)}


def build_version(code, folder, template_obj, run_symbol, timeout):
    """Build one version with its own time budget; return {"status", "errors"} ("timeout" if g++ ran out of time)."""
    if not isinstance(code, str) or not code.strip():
        return {"status": "no_code", "errors": ""}
    try:
        return link_version(code, folder, template_obj, run_symbol, time.perf_counter() + timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "errors": f"Building took longer than {timeout} s and was stopped."}


def shared_weak_symbols(folder, template_obj, deadline):
    """On Linux (ELF), return snippet.o's weak symbols that must stay global for the link: DW.ref.* (how the
    unwinder finds the personality routine and typeinfo; hidden, catch no longer matches) and weak definitions
    the harness also has (std::vector<uint64_t> code). template.o is linked first, and the ELF linker keeps the
    first copy of a weak COMDAT symbol, so for anything the harness calls out of line its own copy is used.
    On Windows (PE/COFF) hiding them works, so nothing is kept (as before)."""
    if os.name == "nt":
        return []
    nm = shutil.which("nm", path=os.path.dirname(shutil.which(GXX))) or "nm"
    defined = {}
    for name, obj in (("snippet", "snippet.o"), ("template", template_obj)):
        rc, out, _ = run_cmd([nm, "--defined-only", obj], folder, max(0.1, deadline - time.perf_counter()))
        fields = [line.split() for line in out.splitlines()] if rc == 0 else []
        defined[name] = {f[2]: f[1] for f in fields if len(f) == 3}
    weak = {s for s, kind in defined["snippet"].items() if kind in ("W", "V", "u")}
    return sorted(s for s in weak if s.startswith("DW.ref.") or s in defined["template"])


def link_version(code, folder, template_obj, run_symbol, deadline):
    """Compile, check calls, hide helper symbols and link one version into folder/bench.exe; return {"status", "errors"}."""
    ok, errors = build_object(code, folder, deadline)
    if not ok:
        return {"status": "compile_error", "errors": errors}
    bad = forbidden_imports(folder, max(0.1, deadline - time.perf_counter()))
    if bad:
        return {"status": "refused", "errors": "Not run: the code calls " + ", ".join(bad[:5]) +
                ". Only computation is allowed (no shell, files, environment, threads or raw output)."}
    # Keep only run() global: a snippet that defines freopen, fflush, ... can't replace the harness's copies
    objcopy = shutil.which("objcopy", path=os.path.dirname(shutil.which(GXX))) or "objcopy"
    keep = [run_symbol, *shared_weak_symbols(folder, template_obj, deadline)]
    rc, _, err = run_cmd([objcopy, *(f"--keep-global-symbol={k}" for k in keep), "snippet.o"], folder,
                         max(0.1, deadline - time.perf_counter()))
    if rc != 0:
        return {"status": "refused", "errors": "Not run: couldn't prepare the object file: " + trim_lines(err)}
    rc, _, err = run_gxx([*CXX_FLAGS, template_obj, "snippet.o", "-o", "bench.exe"], folder,
                         max(0.1, deadline - time.perf_counter()))
    if rc != 0:
        if "undefined reference to `run(" in err:
            return {"status": "link_error", "errors": f"The code must define {RUN_SIGNATURE}."}
        return {"status": "link_error", "errors": trim_lines(err)}
    return {"status": "built", "errors": ""}


def run_once(folder, timeout):
    """Run folder/bench.exe once with a minimal environment; return (status, detail, cases, ns, checksum, seconds)."""
    start = time.perf_counter()
    try:
        proc = subprocess.Popen([os.path.join(folder, "bench.exe")], cwd=folder, env=bench_env(),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                encoding="utf-8", errors="replace", start_new_session=(os.name != "nt"))
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
            return "timeout", f"Stopped: run() didn't finish within {timeout:.0f} s.", {}, None, None, timeout
    except OSError as e:
        return "crashed", f"Couldn't start the program: {e}", {}, None, None, 0.0
    return (*parse_run(proc.returncode, out), time.perf_counter() - start)


SHRINK_BUDGET_S = 15  # time for finding the smallest failing prefix of a generated input
ONE_RE = re.compile(r"INPUT\|(\d+)\|(\d+)\|([\d,]*)\nONE\|(\d+)\n?")


def run_one(folder, k, m, timeout):
    """Run folder/bench.exe on the first m values of generated input k; return (profile, size, values, result or
    the reason it didn't finish)."""
    try:
        rc, out, _ = run_cmd([os.path.join(folder, "bench.exe"), "--one", str(k), str(m)], folder, timeout, env=bench_env())
    except subprocess.TimeoutExpired:
        return None, None, "", "timeout"
    match = ONE_RE.fullmatch(out)
    if rc != 0 or not match:
        return None, None, "", f"crashed ({crash_reason(rc)})" if rc != 0 else "tampered"
    return int(match.group(1)), int(match.group(2)), match.group(3), match.group(4)


def shrink(folders, k, budget_s=SHRINK_BUDGET_S):
    """Find the smallest prefix of generated input k on which the versions differ: 0..16 values one by one,
    then bisection; return {"size", "values", "profile", "original", "rewrite"} or None if none was found in time."""
    end = time.perf_counter() + budget_s

    def outcome(m):
        """Return (differs, original's run, rewrite's run) on the first m values."""
        left = max(0.1, end - time.perf_counter())
        o, r = run_one(folders["original"], k, m, left), run_one(folders["rewrite"], k, m, left)
        return o[3] != r[3], o, r

    def found(o, r):
        """Return the shrink result for the runs o and r."""
        return {"size": o[1] if o[1] is not None else r[1], "values": o[2] or r[2],
                "profile": GEN_PROFILES[o[0]] if o[0] is not None else "?", "original": o[3], "rewrite": r[3]}

    _, full, _ = outcome(10 ** 9)
    n = full[1] or 0
    for m in range(min(n, 16) + 1):
        if time.perf_counter() > end:
            return None
        differs, o, r = outcome(m)
        if differs:
            return found(o, r)
    lo, hi = 16, n  # differs at n (that is the failing input), not at 16
    best = outcome(n)
    if not best[0]:
        return None
    while hi - lo > 1 and time.perf_counter() < end:
        mid = (lo + hi) // 2
        cur = outcome(mid)
        if cur[0]:
            hi, best = mid, cur
        else:
            lo = mid
    return found(best[1], best[2])


def describe_shrink(small):
    """Turn a shrink() result into a sentence for the FAIL message."""
    values = f" [{small['values'].replace(',', ', ')}{', ...' if small['size'] > 16 else ''}]" if small["size"] else ""
    return (f" Smallest failing prefix: {small['size']} value(s){values} ({small['profile']} profile): "
            f"original {small['original']}, rewrite {small['rewrite']}.")


def check(original, rewrite, timeout=COMPILE_TIMEOUT_S, run_timeout=RUN_TIMEOUT_S, gen_seed=None):
    """Build (timeout s per version), run, compare and time both versions; return a dict for the page; never raises.
    gen_seed picks the generated inputs (a new random one if None; the result's "gen_seed" says which, to reproduce)."""
    start = time.perf_counter()
    result = {"original": {"status": "no_code", "errors": ""}, "rewrite": {"status": "no_code", "errors": ""},
              "verdict": None, "first_diff": None, "original_ns": None, "rewrite_ns": None, "speedup": None,
              "within_noise": None, "message": "", "seconds": 0.0, "shrunk": None,
              "timing": None, "pinned_core": None, "time_input": None, "direction": None}
    if shutil.which(GXX) is None:
        result["message"] = f"{GXX} wasn't found on PATH. Install g++ (WinLibs on Windows) and restart the app."
        return result
    try:
        with tempfile.TemporaryDirectory(prefix="hotpath_", ignore_cleanup_errors=True) as root:
            result["gen_seed"] = random.SystemRandom().randrange(1, 2 ** 32) if gen_seed is None else gen_seed
            result["message"] = bench_in(root, original, rewrite, result, timeout, run_timeout)
    except subprocess.TimeoutExpired:
        result["message"] = f"g++ timed out after {timeout} s and was stopped."
    except Exception as e:  # last resort: callers rely on "never raises"
        result["message"] = f"Unexpected error while checking: {type(e).__name__}: {e}"
    result["seconds"] = time.perf_counter() - start
    return result


def build_harness(root, timeout, defines=()):
    """Compile bench/template.cpp into root/template.o; return (template_obj, run_symbol, error message or "")."""
    template_obj = os.path.join(root, "template.o")
    rc, _, err = run_gxx([*CXX_FLAGS, "-I", BENCH_INCLUDE, f"-DTIME_N={TIME_N}", f"-DREPS={REPS}", f"-DGEN_CASES={GEN_CASES}", *defines, "-c",
                          TEMPLATE, "-o", template_obj], root, timeout)
    if rc != 0:
        return template_obj, "", "The harness bench/template.cpp didn't compile:\n" + trim_lines(err)
    rc, out, err = run_cmd([shutil.which("nm", path=os.path.dirname(shutil.which(GXX))) or "nm", "-u", template_obj],
                           root, timeout)
    run_symbol = next((n.split()[-1] for n in out.splitlines() if "3run" in n), "")  # run() as the harness calls it
    if rc != 0 or not run_symbol:  # without it objcopy would hide run() too and every link would fail
        return template_obj, "", ("The harness is broken: nm couldn't find run() in bench/template.cpp's object. "
                                  + trim_lines(err))
    return template_obj, run_symbol, ""


def separation(original_times, rewrite_times):
    """Return "faster", "slower" or "same": no overlapping runs (4+ each), or with fewer runs every run 3x apart."""
    if min(len(original_times), len(rewrite_times)) < MIN_CLAIM_ROUNDS:  # too few runs for the no-overlap rule
        if max(rewrite_times) * FEW_RUNS_BAND < min(original_times):
            return "faster"
        if min(rewrite_times) > max(original_times) * FEW_RUNS_BAND:
            return "slower"
        return "same"
    if max(rewrite_times) < min(original_times):
        return "faster"
    if min(rewrite_times) > max(original_times):
        return "slower"
    return "same"


def pin_core():
    """Return the CPU core HOTPATH_PIN_CORE asks timed runs to be pinned to, or None if unset or not a core here."""
    value = os.environ.get("HOTPATH_PIN_CORE", "").strip()
    if not (value.isascii() and value.isdigit()) or int(value) >= (os.cpu_count() or 1):  # "²" is a digit to isdigit, not to int
        return None
    return int(value)


def time_input():
    """Return which input the timed calls use: "market" when HOTPATH_TIME_INPUT=market, else "uniform"."""
    return "market" if os.environ.get("HOTPATH_TIME_INPUT", "").strip().lower() == "market" else "uniform"


def bench_in(root, original, rewrite, result, timeout, run_timeout):
    """Do the work of check() inside the temp folder root, filling result; return the summary message."""
    result["pinned_core"] = pin_core()
    pin = [f"-DPIN_CORE={result['pinned_core']}"] if result["pinned_core"] is not None else []
    result["time_input"] = time_input()
    market = ["-DTIME_MARKET"] if result["time_input"] == "market" else []
    template_obj, run_symbol, error = build_harness(root, timeout, [f"-DGEN_SEED={result['gen_seed']}", *pin, *market])
    if error:
        return error
    folders = {}
    for key, code in (("original", original), ("rewrite", rewrite)):
        folders[key] = os.path.join(root, key)
        os.mkdir(folders[key])
        result[key] = build_version(code, folders[key], template_obj, run_symbol, timeout)  # own budget each
    orig, new = result["original"], result["rewrite"]
    if orig["status"] != "built":
        return f"Nothing to compare: the original didn't build ({orig['status']})."
    first = {}  # first (correctness) run of each version, each with its own half of the run budget
    for key in ("original", "rewrite"):
        if result[key]["status"] == "built":
            status, detail, cases, ns, checksum, seconds = run_once(folders[key], run_timeout / 2)
            result[key].update(status=status, errors=detail, cases=list(cases.items()),
                               times=[percentile(ns, 50)] if ns else [], samples=list(ns or []))
            first[key] = (cases, checksum, seconds)
    if orig["status"] != "ran":
        return f"Nothing to compare: the original {orig['status']} ({orig['errors']})"
    if new["status"] == "no_code":
        return "Nothing to compare: no rewrite."
    if new["status"] != "ran":
        result["verdict"] = "FAIL"
        reason = new["errors"] or new["status"]
        if new["status"] in BUILD_FAILURES:
            return f"FAIL: the rewrite does not build: {reason}"
        return f"FAIL: rewrite {reason[0].lower()}{reason[1:]}"  # e.g. "rewrite crashed on input n=1: ..."
    (o_cases, o_sum, o_sec), (n_cases, n_sum, n_sec) = first["original"], first["rewrite"]
    for name in CASE_NAMES:
        if o_cases[name] != n_cases[name]:
            result.update(verdict="FAIL", first_diff=name)
            if not name.startswith("gen-"):
                return f"FAIL: different output on input {name} (original {o_cases[name]}, rewrite {n_cases[name]})."
            result["shrunk"] = shrink(folders, int(name.removeprefix("gen-")))
            return (f"FAIL: different output on input {name} (generated, seed {result['gen_seed']}): original "
                    f"{o_cases[name]}, rewrite {n_cases[name]}." + (describe_shrink(result["shrunk"]) if result["shrunk"] else ""))
    if o_sum != n_sum:
        result.update(verdict="FAIL", first_diff="timed inputs")
        return "FAIL: different output on the timed inputs (same size, other seeds), e.g. a cached answer."
    result["sanitizers"] = sanitize(original, rewrite, result["gen_seed"], shape=result["time_input"])  # same output isn't enough: UB can match by luck
    fail, sanitizer_note = sanitize_verdict(result["sanitizers"])
    if fail:
        result.update(verdict="FAIL", first_diff="sanitizers")
        return fail
    result["verdict"] = "PASS"
    message = (f"PASS: same output on all {len(FIXED_CASES) + 1} fixed and {GEN_CASES} generated inputs "
               f"(seed {result['gen_seed']}) and the timed inputs." + sanitizer_note)
    budget_end = time.perf_counter() + run_timeout / 2
    rounds, incomplete = 1, ""
    while rounds < BENCH_ROUNDS and not incomplete and time.perf_counter() + o_sec + n_sec < budget_end:
        for key in ("original", "rewrite"):  # alternate; rounds that can't fit in the budget are skipped
            status, detail, cases, ns, checksum, _ = run_once(folders[key], max(0.1, budget_end - time.perf_counter()))
            if status != "ran":  # keep the times already measured
                incomplete = f" Timing incomplete: the {key} {status} in a timing run, so fewer rounds were used."
                break
            if dict(cases) != first[key][0] or checksum != first[key][1]:
                result.update(verdict="FAIL", first_diff="timing run")
                return f"FAIL: the {key}'s output changed between runs (uninitialised memory or a timer?)."
            result[key]["times"].append(percentile(ns, 50))  # this run's median
            result[key]["samples"] += ns  # every call, pooled over the runs
        else:
            rounds += 1
    message += incomplete
    result["original_ns"], result["rewrite_ns"] = min(orig["times"]), min(new["times"])
    result["timing"] = {key: timing_summary(result[key]["samples"]) for key in ("original", "rewrite")}
    if min(result["original_ns"], result["rewrite_ns"]) < MIN_TIMED_NS:
        return message + " Too fast to time (under 10 us per call), so no speed-up is claimed."
    result["speedup"] = result["original_ns"] / result["rewrite_ns"]
    result["direction"] = separation(orig["times"], new["times"])
    result["within_noise"] = result["direction"] == "same"
    if rounds < MIN_CLAIM_ROUNDS:
        return message + (f" Only {rounds} timing run(s) fit, so a difference counts only beyond "
                          f"{FEW_RUNS_BAND:g}x.")
    return message + (f" Timed over {rounds} alternating run(s)." if rounds < BENCH_ROUNDS else "")


# ---- Sanitizer stage: the same checks and harness, built with ASan + UBSan by Linux g++ (WSL on Windows) ----
# MinGW g++ has no ASan/UBSan runtime (cannot find -lasan, 17 Dec), so this runs verify.py itself under WSL's
# python3: the header check, the call allow-list and objcopy all run again on the Linux build, so code that takes
# an `#ifdef __linux__` branch is checked like any other.
SANITIZE = os.environ.get("HOTPATH_SANITIZE", "1") != "0"  # "0" turns the stage off (it then says so)
WSL_DISTRO = os.environ.get("HOTPATH_WSL_DISTRO", "Ubuntu")
SANITIZE_TIMEOUT_S = 120  # whole stage: WSL start, 2 sanitizer builds (~3.5 s each) and 2 runs
SANITIZE_CXX_FLAGS = ["-O1", "-g", "-fno-working-directory", "-std=c++20", "-pthread", "-fmax-errors=10", "-fsanitize=address,undefined",
                      "-fno-sanitize-recover=all", "-fno-omit-frame-pointer"]
SANITIZER_ENV = {"ASAN_OPTIONS": "detect_leaks=0:exitcode=86",  # leaks don't change output; reported elsewhere
                 "UBSAN_OPTIONS": "halt_on_error=1:print_stacktrace=1"}
SANITIZER_REPORT = re.compile(r"runtime error: .*|ERROR: AddressSanitizer: .*")


def sanitizer_report(stderr):
    """Return the sanitizer's first report line with the snippet line it points at, or "" if there is none."""
    m = SANITIZER_REPORT.search(stderr)
    if not m:
        return ""
    line = re.search(r"snippet\.(?:cpp|ii):(\d+)", stderr[max(0, m.start() - 200):])
    first = m.group(0).split(" on address ")[0].split(" at pc ")[0].strip()  # addresses differ every run
    return first + (f" (snippet line {line.group(1)})" if line else "")


def sanitize_version(code, folder, template_obj, run_symbol, timeout):
    """Build and run one version with the sanitizers; return {"status", "report"} (status "clean" if no report)."""
    built = build_version(code, folder, template_obj, run_symbol, timeout)
    if built["status"] != "built":
        return {"status": built["status"], "report": trim_lines(built["errors"], 3)}
    try:
        rc, out, err = run_cmd([os.path.join(folder, "bench.exe")], folder, timeout, env={**bench_env(), **SANITIZER_ENV})
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "report": f"didn't finish within {timeout:.0f} s in the sanitizer build"}
    report = sanitizer_report(err)
    if report:
        return {"status": "sanitizer_error", "report": report}
    status, detail, *_ = parse_run(rc, out)
    return {"status": "clean" if status == "ran" else status, "report": detail}


def sanitize_here(original, rewrite, gen_seed=1, timeout=SANITIZE_TIMEOUT_S, shape="uniform"):
    """Run the sanitizer stage with this machine's g++ (Linux) on the given timed input; return {"status": "ran", ...}."""
    global CXX_FLAGS
    CXX_FLAGS = SANITIZE_CXX_FLAGS  # this process does only the sanitizer stage (it is started for it)
    deadline = time.perf_counter() + timeout
    with tempfile.TemporaryDirectory(prefix="hotpath_san_") as root:
        market = ["-DTIME_MARKET"] if shape == "market" else []  # the same timed input the main run was judged on
        template_obj, run_symbol, error = build_harness(root, timeout, ["-DHOTPATH_SANITIZE", f"-DGEN_SEED={int(gen_seed)}",
                                                                        *market])
        if error:
            return {"status": "skipped", "reason": error}
        out = {"status": "ran"}
        for key, code in (("original", original), ("rewrite", rewrite)):
            folder = os.path.join(root, key)
            os.mkdir(folder)
            out[key] = sanitize_version(code, folder, template_obj, run_symbol,
                                        max(1.0, (deadline - time.perf_counter()) / 2))
        return out


def to_wsl_path(path):
    """Turn a Windows path like C:\\a b\\x.cpp into the WSL path /mnt/c/a b/x.cpp."""
    path = os.path.abspath(path).replace("\\", "/")
    return f"/mnt/{path[0].lower()}{path[2:]}" if re.match(r"^[A-Za-z]:/", path) else path


def sanitize(original, rewrite, gen_seed=1, timeout=SANITIZE_TIMEOUT_S, shape="uniform"):
    """Run the sanitizer stage (in WSL on Windows) on the given timed input; return its result or a skip; never raises."""
    if not SANITIZE:
        return {"status": "skipped", "reason": "turned off (HOTPATH_SANITIZE=0)"}
    if os.name == "nt":
        if shutil.which("wsl") is None:
            return {"status": "skipped", "reason": "WSL isn't installed (MinGW g++ has no ASan/UBSan)"}
        prefix, script = ["wsl", "-d", WSL_DISTRO, "--", "python3"], to_wsl_path(os.path.join(ROOT, "verify.py"))
    else:
        prefix, script = [sys.executable], os.path.join(ROOT, "verify.py")
    try:
        with tempfile.TemporaryDirectory(prefix="hotpath_san_", ignore_cleanup_errors=True) as tmp:
            paths = []
            for key, code in (("original", original), ("rewrite", rewrite)):
                paths.append(os.path.join(tmp, key + ".cpp"))
                with open(paths[-1], "w", encoding="utf-8", errors="replace", newline="\n") as f:
                    f.write(code)
            args = [to_wsl_path(p) for p in paths] if os.name == "nt" else paths
            rc, out, err = run_cmd([*prefix, script, "--sanitize-json", *args, str(int(gen_seed)), shape], tmp, timeout)
    except subprocess.TimeoutExpired:
        return {"status": "skipped", "reason": f"the sanitizer stage took longer than {timeout} s"}
    except OSError as e:
        return {"status": "skipped", "reason": f"couldn't start it: {e}"}
    try:
        result = json.loads(out.strip().splitlines()[-1])
        if result.get("status") in ("ran", "skipped"):
            return result
    except (ValueError, IndexError, AttributeError):
        pass
    why = (err or out).replace("\x00", "").strip().splitlines()  # wsl.exe prints its own errors in UTF-16
    return {"status": "skipped", "reason": f"{WSL_DISTRO} in WSL didn't run it ({why[0][:160] if why else f'exit {rc}'})"}


def sanitize_verdict(san):
    """Turn a sanitizer result into (fail message or "", note to append): only the rewrite's bugs fail it."""
    if san["status"] != "ran":
        return "", f" Sanitizers not run: {san['reason']}."
    o, r = san["original"], san["rewrite"]
    if r["status"] == "sanitizer_error":
        return f"FAIL: ASan/UBSan found a bug in the rewrite: {r['report']}", ""
    if r["status"] in ("crashed", "timeout", "tampered", "refused"):
        return f"FAIL: the rewrite {r['status']} in the sanitizer build (Linux g++): {r['report']}", ""
    note = " ASan/UBSan: clean." if r["status"] == "clean" else \
        f" Sanitizers couldn't check the rewrite ({r['status']} with Linux g++: {r['report'].splitlines()[0][:120]})."
    if o["status"] == "sanitizer_error":
        note += f" The original has a bug the rewrite doesn't: {o['report']}"
    return "", note


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "--sanitize-json":  # started by sanitize(): one JSON line out
        try:
            sources = []
            for p in sys.argv[2:4]:
                with open(p, encoding="utf-8") as f:
                    sources.append(f.read())
            print(json.dumps(sanitize_here(*sources, gen_seed=int(sys.argv[4]), shape=sys.argv[5])))
        except Exception as e:  # sanitize() reads only the last line; this must always be JSON
            print(json.dumps({"status": "skipped", "reason": f"{type(e).__name__}: {e}"}))
        sys.exit(0)
    if len(sys.argv) == 4 and sys.argv[1] == "--bench":
        try:
            sources = []
            for p in sys.argv[2:]:
                with open(p, encoding="utf-8") as f:
                    sources.append(f.read())
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(f"Error: couldn't read a file: {e}")
        r = check(*sources)
        for key, path in (("original", sys.argv[2]), ("rewrite", sys.argv[3])):
            v = r[key]
            t = (r["timing"] or {}).get(key)
            ns = (f", median {t['median_ns'] / 1e6:.3f} ms, p90 {t['p90_ns'] / 1e6:.3f} ms, max {t['max_ns'] / 1e6:.3f} ms"
                  f" over {t['calls']} calls" if t else "")
            print(f"{key:8} {path}: {v['status']}{ns}")
            if v["errors"]:
                print("   " + v["errors"].replace("\n", "\n   "))
        if r["speedup"]:
            noise = " (within noise)" if r["within_noise"] else ""
            print(f"speed-up: {r['speedup']:.2f}x{noise}")
        print(f"{r['message']} ({r['seconds']:.1f} s)")
        sys.exit(0)
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/map_orderbook.cpp"
    try:
        with open(path, encoding="utf-8") as f:
            result = compile_code(f.read())
    except (OSError, UnicodeDecodeError) as e:
        print(f"Error: couldn't read {path}: {e}")
    else:
        print(f"{path}: {'compiles' if result['ok'] else 'does NOT compile'} ({result['seconds']:.2f} s)")
        if result["errors"]:
            print(result["errors"])
