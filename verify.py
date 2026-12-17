"""Check C++ with g++. Step 6: does it compile? (Linking, equivalence and timing come in step 7.)"""

import functools
import os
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


def run_cmd(cmd, cwd, timeout):
    """Run a program in cwd and return (exit code, stdout, stderr); raises TimeoutExpired after killing its tree."""
    proc = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL,  # #include "CON" can't read our console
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
CASE_NAMES = ["n=0", "n=1", "n=7", "n=1000", "sorted", "reverse-sorted", "all-equal", "all-max", "duplicates",
              f"n={TIME_N}"]  # the harness's inputs, in order (bench/template.cpp)
BENCH_ROUNDS = 5  # runs per version, alternating; the best median is kept (best-of-1 was up to 1.29x apart)
NOISE_BAND = 1.35  # identical code measured up to 1.31x apart (30 trials), so less than 1.35x is "within noise"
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
    free abort rand srand isdigit isalpha isalnum isspace isupper islower toupper tolower printf puts putchar
    sprintf snprintf vsnprintf vsprintf sscanf fprintf fputs fputc fwrite fflush __acrt_iob_func _errno __stack_chk_fail
    __stack_chk_guard ___chkstk_ms sqrt sqrtf pow powf exp expf exp2 log logf log2 log10 sin cos tan asin acos atan
    atan2 sinh cosh tanh floor floorf ceil ceilf round roundf lround llround trunc fmod fmodf fabs hypot cbrt frexp
    ldexp modf""".split())
ALLOWED_RE = re.compile(r"^__mingw_v?(?:s|sn|f)?(?:printf|scanf)$|^__mingw_strto[dfl]d?$|"
                        r"^__(?:u?(?:div|mod)ti3|(?:popcount|clz|ctz|parity|ffs)[dt]i2|bswap[sd]i2|mul[ot]i[34])$")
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
    names = {line.strip().removeprefix("U ").strip() for line in out.splitlines() if line.strip()}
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
    return lines + [r"TIME\|(\d+)\|(\d+)"]


def parse_run(rc, out):
    """Check one run's output line by line; return (status, detail, cases, ns, checksum)."""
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
    return "ran", "", cases, float(m.group(1)), m.group(2)


def build_version(code, folder, template_obj, run_symbol, timeout):
    """Build one version with its own time budget; return {"status", "errors"} ("timeout" if g++ ran out of time)."""
    if not isinstance(code, str) or not code.strip():
        return {"status": "no_code", "errors": ""}
    try:
        return link_version(code, folder, template_obj, run_symbol, time.perf_counter() + timeout)
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "errors": f"Building took longer than {timeout} s and was stopped."}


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
    rc, _, err = run_cmd([objcopy, f"--keep-global-symbol={run_symbol}", "snippet.o"], folder,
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


def check(original, rewrite, timeout=COMPILE_TIMEOUT_S, run_timeout=RUN_TIMEOUT_S):
    """Build (timeout s per version), run, compare and time both versions; return a dict for the page; never raises."""
    start = time.perf_counter()
    result = {"original": {"status": "no_code", "errors": ""}, "rewrite": {"status": "no_code", "errors": ""},
              "verdict": None, "first_diff": None, "original_ns": None, "rewrite_ns": None, "speedup": None,
              "within_noise": None, "message": "", "seconds": 0.0}
    if shutil.which(GXX) is None:
        result["message"] = f"{GXX} wasn't found on PATH. Install g++ (WinLibs on Windows) and restart the app."
        return result
    try:
        with tempfile.TemporaryDirectory(prefix="hotpath_", ignore_cleanup_errors=True) as root:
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
    rc, _, err = run_gxx([*CXX_FLAGS, "-I", BENCH_INCLUDE, f"-DTIME_N={TIME_N}", f"-DREPS={REPS}", *defines, "-c",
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


def bench_in(root, original, rewrite, result, timeout, run_timeout):
    """Do the work of check() inside the temp folder root, filling result; return the summary message."""
    template_obj, run_symbol, error = build_harness(root, timeout)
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
                               times=[ns] if ns is not None else [])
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
            return f"FAIL: different output on input {name} (original {o_cases[name]}, rewrite {n_cases[name]})."
    if o_sum != n_sum:
        result.update(verdict="FAIL", first_diff="timed inputs")
        return "FAIL: different output on the timed inputs (same size, other seeds), e.g. a cached answer."
    result["verdict"] = "PASS"
    message = f"PASS: same output on all {len(CASE_NAMES)} inputs and the timed inputs."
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
            result[key]["times"].append(ns)
        else:
            rounds += 1
    message += incomplete
    result["original_ns"], result["rewrite_ns"] = min(orig["times"]), min(new["times"])
    if min(result["original_ns"], result["rewrite_ns"]) < MIN_TIMED_NS:
        return message + " Too fast to time (under 10 us per call), so no speed-up is claimed."
    result["speedup"] = result["original_ns"] / result["rewrite_ns"]
    result["within_noise"] = 1 / NOISE_BAND <= result["speedup"] <= NOISE_BAND
    return message + (f" Timed over {rounds} alternating run(s)." if rounds < BENCH_ROUNDS else "")


if __name__ == "__main__":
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
            ns = f", best median {min(v['times']) / 1e6:.3f} ms" if v.get("times") else ""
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
