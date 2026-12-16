"""Tests for verify.check: build both versions with bench/template.cpp, run them, compare output, time them."""

import os
import shutil
import sys
import tempfile

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import verify  # noqa: E402
from verify import check, forbidden_imports  # noqa: E402

pytestmark = pytest.mark.skipif(shutil.which(verify.GXX) is None, reason="g++ not on PATH")

HEAD = "#include <cstdint>\n#include <vector>\n"
SUM = HEAD + "uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n  for (auto v : input) s += v;\n  return s;\n}\n"
SUM_PLUS_ONE_IF_7 = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                            "  for (auto v : input) s += v;\n  return input.size() == 7 ? s + 1 : s;\n}\n")
MAP_COUNT = HEAD + "#include <map>\n" + (
    "uint64_t run(const std::vector<uint64_t>& input) {\n  std::map<uint64_t, uint64_t> m;\n"
    "  for (auto v : input) m[v % 256] += v;\n  uint64_t s = 0;\n  for (auto& [k, x] : m) s += k * x;\n  return s;\n}\n")
FLAT_COUNT = HEAD + (
    "uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t m[256] = {};\n"
    "  for (auto v : input) m[v % 256] += v;\n  uint64_t s = 0;\n  for (uint64_t k = 0; k < 256; ++k) s += k * m[k];\n"
    "  return s;\n}\n")


def read_example(name):
    """Return the text of a file in examples/."""
    with open(os.path.join(ROOT, "examples", name), encoding="utf-8") as f:
        return f.read()


def test_same_code_twice_passes_within_noise():
    """Identical versions give the same output on every input and a speed-up the noise band covers."""
    r = check(SUM, SUM)
    assert r["verdict"] == "PASS", r["message"]
    assert r["first_diff"] is None
    assert r["within_noise"] is True
    assert len(r["original"]["cases"]) == len(r["rewrite"]["cases"]) == 5


def test_different_output_fails_and_names_the_case():
    """A rewrite that is wrong only for n=7 fails on exactly that case, and is not timed."""
    r = check(SUM, SUM_PLUS_ONE_IF_7)
    assert r["verdict"] == "FAIL"
    assert r["first_diff"] == "n=7"
    assert "n=7" in r["message"]
    assert r["speedup"] is None


def test_real_speedup_is_measured():
    """std::map counting vs a flat array: same answer, and the flat array is clearly faster."""
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["verdict"] == "PASS", r["message"]
    assert r["speedup"] > 1.5 and r["within_noise"] is False


@pytest.mark.parametrize("body,name", [
    ('#include <cstdlib>\n' + HEAD + 'uint64_t run(const std::vector<uint64_t>& i) { std::system("echo hi"); return 0; }\n',
     "system"),
    ('#include <fstream>\n' + HEAD + 'uint64_t run(const std::vector<uint64_t>& i) { std::ofstream o("x.txt"); o << 1; return 0; }\n',
     "basic_filebuf"),
    ('#include <cstdio>\n#define OPEN fopen\n' + HEAD +
     'uint64_t run(const std::vector<uint64_t>& i) { auto f = OPEN("x.txt", "w"); return f != nullptr; }\n', "fopen"),
    ('#include <cstdlib>\n' + HEAD + 'uint64_t run(const std::vector<uint64_t>& i) { return std::getenv("PATH") != nullptr; }\n',
     "getenv"),
    ('#include <thread>\n' + HEAD + 'uint64_t run(const std::vector<uint64_t>& i) { std::thread t([]{}); t.join(); return 0; }\n',
     "std::thread"),
])
def test_forbidden_call_is_refused_and_never_run(body, name, tmp_path):
    """A rewrite that calls the shell, files, the environment or threads is refused before it runs."""
    marker = tmp_path / "x.txt"
    r = check(SUM, body.replace('"x.txt"', '"' + str(marker).replace("\\", "/") + '"'))
    assert r["rewrite"]["status"] == "refused"
    assert name in r["rewrite"]["errors"]
    assert r["verdict"] is None
    assert not marker.exists()  # it never ran


def test_demo_snippets_import_nothing_forbidden():
    """No false refusals: the demo snippets only use allowed library calls."""
    for name in ("map_orderbook.cpp", "stringstream_parser.cpp"):
        folder = tempfile.mkdtemp(prefix="hotpath_test_")
        try:
            ok, errors = verify.build_object(read_example(name), folder, verify.time.perf_counter() + 30)
            assert ok, errors
            assert forbidden_imports(folder, 30) == [], name
        finally:
            shutil.rmtree(folder, ignore_errors=True)


def test_snippet_cannot_forge_result_lines():
    """Whatever run() prints goes to the null device, so printed CASE lines don't change the verdict."""
    forge = HEAD + "#include <cstdio>\n#include <iostream>\n" + (
        "uint64_t run(const std::vector<uint64_t>& input) {\n"
        '  std::printf("CASE|n=7|0\\nTIME|1\\n"); std::cout << "CASE|n=1|0" << std::endl;\n'
        "  uint64_t s = 0;\n  for (auto v : input) s += v;\n  return input.size() == 7 ? s + 1 : s;\n}\n")
    r = check(SUM, forge)
    assert r["verdict"] == "FAIL" and r["first_diff"] == "n=7"


def test_crash_names_the_input():
    """A rewrite that reads input[0] on an empty input crashes, and the message says on which input."""
    crash = HEAD + "uint64_t run(const std::vector<uint64_t>& input) { return input[0] + input.back(); }\n"
    r = check(SUM, crash)
    assert r["rewrite"]["status"] == "crashed"
    assert "n=0" in r["rewrite"]["errors"] and "n=0" in r["message"]
    assert r["verdict"] == "FAIL"


def test_infinite_loop_times_out_and_cleans_up():
    """A rewrite that never returns is stopped at the run timeout and leaves no temp folder."""
    loop = HEAD + "uint64_t run(const std::vector<uint64_t>& input) { volatile int x = 1; while (x) {} return 0; }\n"
    before = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    r = check(SUM, loop, run_timeout=3)
    after = {d for d in os.listdir(tempfile.gettempdir()) if d.startswith("hotpath_")}
    assert r["rewrite"]["status"] == "timeout"
    assert r["seconds"] < 20
    assert after <= before


def test_missing_run_gives_clear_message():
    """Code without run() fails at link time with a message about the required signature, not a linker dump."""
    r = check(SUM, HEAD + "uint64_t compute(const std::vector<uint64_t>& input) { return 0; }\n")
    assert r["rewrite"]["status"] == "link_error"
    assert "uint64_t run(const std::vector<uint64_t>& input)" in r["rewrite"]["errors"]


def test_empty_rewrite_checks_only_the_original():
    """A not_cpp review has no rewrite: the original is still built and run, no verdict."""
    r = check(SUM, "")
    assert r["original"]["status"] == "ran" and r["rewrite"]["status"] == "no_code"
    assert r["verdict"] is None


def test_compile_error_is_reported_per_version():
    """broken.cpp as the original gives its g++ error; nothing is compared."""
    r = check(read_example("broken.cpp"), SUM)
    assert r["original"]["status"] == "compile_error"
    assert "snippet.cpp:7:40" in r["original"]["errors"]
    assert r["verdict"] is None


@settings(max_examples=8, deadline=None)
@given(st.text(max_size=80), st.text(max_size=80))
def test_check_never_raises(a, b):
    """Any pair of texts gives a result dict, never an exception."""
    r = check(a, b, run_timeout=5)
    assert {"original", "rewrite", "verdict", "message", "seconds"} <= set(r)
