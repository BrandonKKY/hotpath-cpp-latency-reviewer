"""Check C++ with g++. Step 6: does it compile? (Linking, equivalence and timing come in step 7.)"""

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
BENCH_ROUNDS = 5  # runs per version, alternating; the best median is kept (best-of-1 was up to 1.29x apart)
NOISE_BAND = 1.35  # identical code measured up to 1.31x apart (30 trials), so less than 1.35x is "within noise"
RUN_TIMEOUT_S = 60  # total for running both versions
RUN_SIGNATURE = "uint64_t run(const std::vector<uint64_t>& input)"
# Outside calls a snippet may not make (matched on nm -C -u names): shell, files, environment, loading code,
# network, raw output handles, threads. Checking the compiled object also catches macro tricks.
FORBIDDEN = re.compile(r"^(?:__imp_)?(?:_?w?system|_?w?popen|_?w?fopen(?:_s)?|_?w?freopen|_?w?open|_?w?sopen\w*|creat|"
                       r"_?w?remove|_?w?rename|_?unlink|_?w?rmdir|_?w?mkdir|_?w?getenv(?:_s)?|_?w?dupenv_s|_?w?putenv|"
                       r"_?write|_?dup2?|_?fdopen|_get_osfhandle|_?exec\w*|_?spawn\w*|CreateProcess\w*|"
                       r"ShellExecute\w*|WinExec|LoadLibrary\w*|GetProcAddress|dlopen|dlsym|VirtualProtect\w*|"
                       r"VirtualAlloc\w*|socket|connect|WSA\w*|CreateFile\w*|DeleteFile\w*|MoveFile\w*|CopyFile\w*|"
                       r"WriteFile|GetStdHandle|GetCommandLine\w*|__p___w?argv|__w?argv|CreateThread|_beginthread\w*|"
                       r"pthread_create)$"
                       r"|basic_filebuf|__basic_file|std::filesystem::|std::thread::|std::jthread")
CRASH_CODES = {0xC0000005: "access violation (bad pointer or index out of range)", 0xC00000FD: "stack overflow",
               0xC0000094: "integer divide by zero", 0xC0000409: "stack buffer overrun or abort()",
               3: "abort(), usually an uncaught C++ exception (e.g. std::stoi on text that isn't a number)"}
DIFF_HINT = "different output"


def forbidden_imports(folder, timeout):
    """Return the forbidden outside functions snippet.o calls, from nm -C -u (empty list if none)."""
    nm = shutil.which("nm", path=os.path.dirname(shutil.which(GXX))) or shutil.which("nm")
    if nm is None:
        return ["(nm not found next to g++, so the calls can't be checked)"]
    _, out, _ = run_cmd([nm, "-C", "-u", "snippet.o"], folder, timeout)
    names = [line.split(None, 1)[1] if " " in line.strip() else line.strip() for line in out.splitlines() if line.strip()]
    return sorted({n for n in (x.strip() for x in names) if FORBIDDEN.search(n)})


def crash_reason(rc):
    """Describe a non-zero exit code of the harness in words."""
    code = rc & 0xFFFFFFFF
    if rc < 0:
        return f"killed by signal {-rc}"
    return CRASH_CODES.get(code, f"exit code {code:#x}" if code > 255 else f"exit code {code}")


def parse_output(out):
    """Turn harness lines into (cases [(name, value)], times [ns], name of the case that started but never finished)."""
    cases, times, started = [], [], None
    for line in out.splitlines():
        parts = line.split("|")
        if parts[0] == "START" and len(parts) == 2:
            started = parts[1]
        elif parts[0] == "CASE" and len(parts) == 3:
            cases.append((parts[1], parts[2]))
            started = None
        elif parts[0] == "TIME" and len(parts) == 2:
            times.append(float(parts[1]))
    return cases, times, started


def build_version(code, folder, template_obj, deadline):
    """Compile, check imports and link one version into folder/bench.exe; return {"status", "errors"}."""
    if not isinstance(code, str) or not code.strip():
        return {"status": "no_code", "errors": "No code."}
    ok, errors = build_object(code, folder, deadline)
    if not ok:
        return {"status": "compile_error", "errors": errors}
    bad = forbidden_imports(folder, max(0.1, deadline - time.perf_counter()))
    if bad:
        return {"status": "refused", "errors": "Not run: the code calls " + ", ".join(bad[:5]) +
                ". Only computation is allowed (no shell, files, environment, threads or raw output)."}
    rc, _, err = run_gxx([*CXX_FLAGS, template_obj, "snippet.o", "-o", "bench.exe"], folder,
                         max(0.1, deadline - time.perf_counter()))
    if rc != 0:
        if "undefined reference to `run(" in err:
            return {"status": "link_error", "errors": f"The code must define {RUN_SIGNATURE}."}
        return {"status": "link_error", "errors": trim_lines(err)}
    return {"status": "built", "errors": ""}


def run_version(folder, version, timeout):
    """Run folder/bench.exe once and add its cases and time to version; returns False if it crashed or timed out."""
    try:
        rc, out, _ = run_cmd([os.path.join(folder, "bench.exe")], folder, timeout)
    except subprocess.TimeoutExpired:
        version.update(status="timeout", errors=f"Stopped: run() didn't finish within {timeout:.0f} s.")
        return False
    cases, times, started = parse_output(out)
    if rc != 0 or not times:
        where = f" on input {started}" if started else ""
        version.update(status="crashed", errors=f"Crashed{where}: {crash_reason(rc)}.")
        return False
    version.setdefault("cases", cases)
    version.setdefault("times", []).extend(times)
    version["status"] = "ran"
    return True


def check(original, rewrite, timeout=COMPILE_TIMEOUT_S, run_timeout=RUN_TIMEOUT_S):
    """Build, run, compare and time both versions; return a dict for the page (see README); never raises."""
    start = time.perf_counter()
    result = {"original": {"status": "no_code", "errors": ""}, "rewrite": {"status": "no_code", "errors": ""},
              "verdict": None, "first_diff": None, "original_ns": None, "rewrite_ns": None, "speedup": None,
              "within_noise": None, "message": "", "seconds": 0.0}
    if shutil.which(GXX) is None:
        result["message"] = f"{GXX} wasn't found on PATH. Install g++ (WinLibs on Windows) and restart the app."
        return result
    try:
        with tempfile.TemporaryDirectory(prefix="hotpath_", ignore_cleanup_errors=True) as root:
            result["message"] = bench_in(root, original, rewrite, result, start + timeout, run_timeout)
    except subprocess.TimeoutExpired:
        result["message"] = f"g++ timed out after {timeout} s and was stopped."
    except Exception as e:  # last resort: callers rely on "never raises"
        result["message"] = f"Unexpected error while checking: {type(e).__name__}: {e}"
    result["seconds"] = time.perf_counter() - start
    return result


def bench_in(root, original, rewrite, result, deadline, run_timeout):
    """Do the work of check() inside the temp folder root, filling result; return the summary message."""
    template_obj = os.path.join(root, "template.o")
    rc, _, err = run_gxx([*CXX_FLAGS, "-I", BENCH_INCLUDE, f"-DTIME_N={TIME_N}", f"-DREPS={REPS}", "-c", TEMPLATE,
                          "-o", template_obj], root, max(0.1, deadline - time.perf_counter()))
    if rc != 0:
        return "The harness bench/template.cpp didn't compile:\n" + trim_lines(err)
    folders = {}
    for key, code in (("original", original), ("rewrite", rewrite)):
        folders[key] = os.path.join(root, key)
        os.mkdir(folders[key])
        result[key] = build_version(code, folders[key], template_obj, deadline)
    built = [k for k in folders if result[k]["status"] == "built"]
    run_deadline = time.perf_counter() + run_timeout
    for key in built:  # first run: correctness (and one timing)
        run_version(folders[key], result[key], max(0.1, run_deadline - time.perf_counter()))
    orig, new = result["original"], result["rewrite"]
    if orig["status"] != "ran" or new["status"] not in ("ran", "crashed", "timeout"):
        return "Nothing to compare: " + ("the original didn't run." if orig["status"] != "ran" else "no rewrite ran.")
    if new["status"] != "ran":
        result["verdict"] = "FAIL"
        return f"FAIL: rewrite {new['errors'][0].lower()}{new['errors'][1:]}"
    for (name, a), (_, b) in zip(orig["cases"], new["cases"]):
        if a != b:
            result.update(verdict="FAIL", first_diff=name)
            return f"FAIL: {DIFF_HINT} on input {name} (original {a}, rewrite {b})."
    for _ in range(BENCH_ROUNDS - 1):  # same output everywhere: time both, alternating
        for key in ("original", "rewrite"):
            if not run_version(folders[key], result[key], max(0.1, run_deadline - time.perf_counter())):
                result["verdict"] = "FAIL"
                return f"FAIL: the {key} {result[key]['status']} while timing ({result[key]['errors']})"
    result["original_ns"], result["rewrite_ns"] = min(orig["times"]), min(new["times"])
    result["speedup"] = result["original_ns"] / max(result["rewrite_ns"], 1.0)
    result["within_noise"] = 1 / NOISE_BAND <= result["speedup"] <= NOISE_BAND
    result["verdict"] = "PASS"
    return f"PASS: same output on all {len(orig['cases'])} inputs."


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
