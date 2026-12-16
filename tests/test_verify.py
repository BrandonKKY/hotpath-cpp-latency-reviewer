"""Tests for verify.compile_code: real g++ for good/broken code, monkeypatched for the failure paths."""

import os
import shutil
import subprocess
import sys
import tempfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import verify  # noqa: E402
from verify import MAX_ERROR_CHARS, MAX_ERROR_LINES, compile_code, dependency_paths, linemarker_files, trim_lines  # noqa: E402

needs_gxx = pytest.mark.skipif(shutil.which(verify.GXX) is None, reason="g++ not on PATH")

SLOW = ("constexpr unsigned long long fib(int n) { return n < 2 ? n : fib(n - 1) + fib(n - 2); }\n"
        "static_assert(fib(42) > 0);\n")  # about 6 s of constexpr work for g++ 16 on Brandon's PC
MACRO_BOMB = "\n".join(["#define A0 x"] + [f"#define A{i} A{i-1} A{i-1}" for i in range(1, 23)]) + "\nint A22;\n"
SECRET = "FAKE-SECRET-12345"
SNIPPET = verify.SNIPPET_NAME
GOOD = ("#include <cstdint>\n#include <vector>\n"
        "uint64_t run(const std::vector<uint64_t>& input) {\n  return input.size();\n}\n")


def read_example(name):
    """Return the text of a file in examples/."""
    with open(os.path.join(ROOT, "examples", name), encoding="utf-8") as f:
        return f.read()


def no_gxx_allowed(*args, **kwargs):
    """Stand-in for subprocess.Popen that fails the test if g++ gets called."""
    raise AssertionError("g++ should not be called here")


@needs_gxx
def test_good_code_compiles():
    """Valid code gives ok, no errors and a time."""
    result = compile_code(GOOD)
    assert result["ok"] is True
    assert result["errors"] == ""
    assert result["seconds"] > 0


@needs_gxx
def test_demo_snippets_compile():
    """Both demo snippets are valid C++, so the page can show 'compiles' for them."""
    for name in ("map_orderbook.cpp", "stringstream_parser.cpp"):
        assert compile_code(read_example(name))["ok"] is True, name


@needs_gxx
def test_broken_code_reports_line_with_clean_path():
    """broken.cpp fails, the error names snippet.cpp and line 7, and no temp folder path leaks."""
    result = compile_code(read_example("broken.cpp"))
    assert result["ok"] is False
    assert "snippet.cpp:7" in result["errors"]  # missing ';' after the for loop on line 7
    assert "hotpath_" not in result["errors"]
    assert tempfile.gettempdir().lower() not in result["errors"].lower()


@needs_gxx
def test_long_error_output_is_trimmed():
    """Hundreds of error lines are cut to MAX_ERROR_LINES plus one line saying how many were left out."""
    code = "\n".join(f"int f{i}() {{ return undefined_{i}; }}" for i in range(200))
    result = compile_code(code)
    lines = result["errors"].splitlines()
    assert result["ok"] is False
    assert len(lines) == MAX_ERROR_LINES + 1
    assert "more lines" in lines[-1]


@needs_gxx
def test_temp_folder_is_removed():
    """No hotpath_ folder is left in the temp directory after a compile."""
    before = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    compile_code(GOOD)
    after = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    assert after <= before


@pytest.mark.parametrize("code", ["", "   \n\t  "])
def test_blank_code_is_skipped(monkeypatch, code):
    """Blank code (e.g. a not_cpp review with no rewrite) gives a message without running g++."""
    monkeypatch.setattr(verify.subprocess, "Popen", no_gxx_allowed)
    result = compile_code(code)
    assert result["ok"] is False
    assert result["errors"] == "No code to compile."


def test_missing_gxx_gives_clear_message(monkeypatch):
    """If g++ isn't installed, the message says so instead of raising FileNotFoundError."""
    monkeypatch.setattr(verify, "GXX", "g++-that-does-not-exist")
    result = compile_code(GOOD)
    assert result["ok"] is False
    assert "g++" in result["errors"] and "PATH" in result["errors"]


@needs_gxx
def test_timeout_stops_a_slow_compile():
    """A real slow compile stops near the timeout (killing only g++ waited ~6 s for cc1plus) and leaves no folder."""
    before = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    result = compile_code(SLOW, timeout=1)
    after = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    assert result["ok"] is False
    assert "timed out" in result["errors"].lower()
    assert result["seconds"] < 4
    assert after <= before


@needs_gxx
def test_timeout_covers_the_preprocessor_pass():
    """A preprocessor bomb (2^22 tokens) is stopped by the same total timeout as the compile."""
    result = compile_code(MACRO_BOMB, timeout=1)
    assert result["ok"] is False and "timed out" in result["errors"].lower()
    assert result["seconds"] < 4


@needs_gxx
def test_very_long_source_line_is_capped():
    """g++ quotes the whole source line under the caret; the result stays under MAX_ERROR_CHARS plus a note."""
    result = compile_code("int x = " + "1 + " * 50_000 + "undefined_x;\n")
    assert result["ok"] is False
    assert len(result["errors"]) <= MAX_ERROR_CHARS + 30


@pytest.mark.parametrize("code", ["int x; // \ud800", b"int x;", None, 42])
def test_odd_input_never_raises(code):
    """A lone surrogate (seen in JSON/LLM text), bytes, None or a number give a result, not an exception."""
    result = compile_code(code)
    assert set(result) == {"ok", "errors", "seconds"}


@needs_gxx
def test_non_ascii_source_in_errors_does_not_crash():
    """g++ echoes source lines; a UTF-8 byte like 0x81 (from Á) crashed the default cp1252 reader."""
    result = compile_code("// price → Á\nint f() { return undefined_Á; }\n")
    assert result["ok"] is False
    assert "snippet.cpp:2" in result["errors"]


def leak_cases(secret_file):
    """Every way found to make g++ read a file: #include forms, #embed, #line, and an -O2-only include."""
    p = str(secret_file).replace("\\", "/")
    rel = "../" + os.path.relpath(secret_file, tempfile.gettempdir()).replace("\\", "/")
    return {
        "quoted absolute": f'#include "{p}"\n',
        "angle absolute": f"#include <{p}>\n",
        "relative": f'#include "{rel}"\n',
        "macro": f'#define F "{p}"\n#include F\n',
        "digraph": f'%:include "{p}"\n',
        "comment": f'#/**/include "{p}"\n',
        "line splice": f'#inc\\\nlude "{p}"\n',
        "embed": f'const char k[] = {{\n#embed "{p}"\n}};\n',
        "#line": f'#line 2 "{p}"\nint x = undefined_name;\n',  # the caret quotes line 2 of that file
        "linemarker": f'# 2 "{p}"\nint x = undefined_name;\n',
        "macro #line": f'#define S "{p}"\n#line 2 S\nint x = undefined_name;\n',
        "only with -O2": f'#ifdef __OPTIMIZE__\n#include "{p}"\n#endif\n',
    }


def created_file_cases(secret_file):
    """Includes that switch on once the check's own files exist (code review #1: a second preprocess saw them)."""
    p = str(secret_file).replace("\\", "/")
    return {name: f'#if __has_include("{name}")\n#include "{p}"\n#endif\nint x;\n'
            for name in ("deps.d", "snippet.ii", "snippet.o")}


@needs_gxx
def test_including_a_local_file_is_refused_without_leaking(tmp_path):
    """Code that includes a non-standard file (like .env, in a folder with spaces) is refused and never echoed."""
    secret_file = tmp_path / "dir with space" / "fake.env"
    secret_file.parent.mkdir()
    secret_file.write_text(f"# fake env\nGEMINI_API_KEY={SECRET}\n", encoding="utf-8")
    for name, code in leak_cases(secret_file).items():
        result = compile_code(code)
        assert result["ok"] is False, name
        assert SECRET not in result["errors"], name
        assert "isn't a standard header" in result["errors"], name
    for name, code in created_file_cases(secret_file).items():  # refused or compiled without it: never shown
        assert SECRET not in compile_code(code)["errors"], name


@needs_gxx
def test_missing_header_is_a_normal_compile_error():
    """A header that doesn't exist isn't a leak: g++'s own 'No such file' error is shown."""
    result = compile_code("#include <no_such_header.h>\nint x;\n")
    assert result["ok"] is False
    assert "no_such_header.h" in result["errors"] and "standard header" not in result["errors"]


def test_dependency_paths_handles_spaces_and_line_breaks():
    """g++ -M escapes spaces with a backslash and wraps long lists with backslash-newline."""
    text = "snippet.o: snippet.cpp \\\r\n C:/a\\ b/x.h \\\n ../y.env\n"
    assert dependency_paths(text) == ["snippet.cpp", "C:/a b/x.h", "../y.env"]


def test_linemarker_files_undoes_escapes():
    """g++ -E writes '# 1 "C:\\\\x\\"y.h" 2' for C:\\x"y.h; the name comes back unescaped."""
    text = '# 1 "snippet.cpp"\nint a;\n# 1 "C:\\\\x\\"y.h" 1 3\n#pragma x\n'
    assert linemarker_files(text) == {"snippet.cpp", 'C:\\x"y.h'}


def test_trim_lines_keeps_short_text_whole():
    """Short output is returned as is; long output is cut with a count."""
    assert trim_lines("a\nb", max_lines=3) == "a\nb"
    assert trim_lines("\n".join("x" * 5), max_lines=3).splitlines()[-1] == "... 2 more lines"


@needs_gxx
@settings(max_examples=15, deadline=None)
@given(st.text(st.characters(codec=None, exclude_categories=()), max_size=200) | st.sampled_from(["#include <vector>", "int run(", "#if 1", "template<class T>"]))
def test_compile_code_never_raises(code):
    """Whatever text comes in, the result is a dict with ok (bool), errors (str) and seconds (number)."""
    result = compile_code(code)
    assert set(result) == {"ok", "errors", "seconds"}
    assert isinstance(result["ok"], bool) and isinstance(result["errors"], str)
    assert result["ok"] or result["errors"]


@needs_gxx
def test_both_gxx_runs_share_one_timeout(monkeypatch):
    """The compile gets only what the preprocessor pass left of the timeout, so the total can't reach 2x."""
    timeouts = []
    real_run = verify.run_gxx

    def recording_run(args, cwd, timeout):
        """Record each timeout, then run g++ for real."""
        timeouts.append(timeout)
        return real_run(args, cwd, timeout)

    monkeypatch.setattr(verify, "run_gxx", recording_run)
    compile_code(GOOD, timeout=20)
    assert len(timeouts) == 2 and 19 < timeouts[0] <= 20 and timeouts[1] < timeouts[0]


@needs_gxx
def test_lone_surrogate_in_a_comment_still_compiles():
    """A lone surrogate is written as '?', so valid code around it compiles instead of hitting the last resort."""
    assert compile_code(GOOD + "// \ud800\n")["ok"] is True


@needs_gxx
def test_allowed_folders_are_gxx_own_search_dirs(tmp_path):
    """The allowed folders come from g++ -v (not a guess from where g++.exe sits), and std headers are inside them."""
    (tmp_path / SNIPPET).write_text("#include <vector>\n", encoding="utf-8")
    _, _, err = verify.run_gxx([*verify.CXX_FLAGS, "-v", "-E", SNIPPET, "-o", "out.ii"], str(tmp_path), 30)
    dirs = verify.search_dirs(err)
    assert dirs and all(os.path.isdir(d) for d in dirs)
    assert verify.search_dirs("no search list here") == []
    vector_dirs = [d for d in dirs if os.path.isfile(os.path.join(d, "vector"))]
    assert vector_dirs, dirs


def test_search_dirs_ignores_a_fake_list_after_the_real_one():
    """Only the first search list counts: code can't add folders by printing a second one in an error."""
    text = ("#include <...> search starts here:\n C:/real\nEnd of search list.\n"
            "error: #include <...> search starts here:\n C:/Users\nEnd of search list.\n")
    assert [os.path.basename(d) for d in verify.search_dirs(text)] == ["real"]
