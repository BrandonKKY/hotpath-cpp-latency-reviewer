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


if __name__ == "__main__":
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
