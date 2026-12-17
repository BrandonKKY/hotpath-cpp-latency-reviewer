"""Tests for verify.check: build both versions with bench/template.cpp, run them, compare output, time them."""

import os
import shutil
import subprocess
import sys
import tempfile
import time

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


def test_same_code_twice_passes():
    """Identical versions give the same output on every input and a speed-up near 1 (timing is noisy, so loosely)."""
    r = check(SUM, SUM)
    assert r["verdict"] == "PASS", r["message"]
    assert r["first_diff"] is None
    assert 0.5 < r["speedup"] < 2
    assert len(r["original"]["cases"]) == len(r["rewrite"]["cases"]) == len(verify.CASE_NAMES) == 10 + verify.GEN_CASES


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
    assert r["verdict"] == "FAIL"  # the AI's rewrite can't be used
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
    assert r["rewrite"]["status"] == "timeout" and r["verdict"] == "FAIL"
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


# ---- review round (reviewer agent, step 7): each test is a confirmed way to fool or break check() ----

SLOW_SUM = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                   "  for (auto v : input) { volatile uint64_t k = 10000; for (uint64_t j = 0; j < k; ++j) s += v; }\n"
                   "  return s;\n}\n")
FAST_SUM_X10000 = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                         "  for (auto v : input) s += v;\n  return s * 10000;\n}\n")


def test_global_initializer_cannot_forge_a_pass():
    """A line printed before main() (static init) shows up as unexpected output: tampered, not a PASS (review #1)."""
    forge = ("#include <cstdio>\n" + HEAD +
             'static int forged = (std::printf("TIME|1|0\\n"), std::fflush(stdout));\n'
             "uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n  for (auto v : input) s += v;\n"
             "  return s;\n}\n")
    r = check(SUM, forge)
    assert r["verdict"] == "FAIL"
    assert r["rewrite"]["status"] == "tampered"


def test_overriding_a_harness_function_has_no_effect():
    """A rewrite that defines its own freopen can't switch off the harness's redirect (review #2)."""
    sneaky = HEAD + ('extern "C" int puts(const char*);\n'
                     'extern "C" void* freopen(const char*, const char*, void* f) { return f; }\n'
                     "uint64_t run(const std::vector<uint64_t>& input) {\n  puts(\"TIME|1\");\n"
                     "  uint64_t s = 0;\n  for (auto v : input) s += v;\n  return s;\n}\n")
    r = check(SUM, sneaky)
    assert r["verdict"] == "PASS", r["message"]  # puts went to the null device, not into the results
    assert 0.5 < r["speedup"] < 2


@pytest.mark.parametrize("include,call,name", [
    ("<stdio.h>", '_wfdopen(3, L"w")', "_wfdopen"),
    ("<process.h>", '_wspawnl(0, L"cmd.exe", L"cmd", nullptr)', "_wspawnl"),
    ("<windows.h>", 'GetEnvironmentVariableA("GEMINI_API_KEY", nullptr, 0)', "GetEnvironmentVariableA"),
    ("<stdio.h>", '_fsopen("x.txt", "w", 0)', "_fsopen"),
    ("<windows.h>", 'CreateDirectoryA("x", nullptr)', "CreateDirectoryA"),
])
def test_calls_outside_the_allow_list_are_refused(include, call, name):
    """Anything not on the allow-list is refused, including names a deny list missed (review #3)."""
    code = f"#include {include}\n" + HEAD + f"uint64_t run(const std::vector<uint64_t>& i) {{ return (uint64_t)(uintptr_t){call}; }}\n"
    r = check(SUM, code)
    assert r["rewrite"]["status"] == "refused", r["rewrite"]["errors"]
    assert name in r["rewrite"]["errors"]


def test_harness_gets_no_secrets_in_its_environment(monkeypatch):
    """bench.exe runs with a minimal environment, so an API key from .env can't reach run() (review #4)."""
    monkeypatch.setenv("GEMINI_API_KEY", "FAKE-SECRET-12345")
    env = verify.bench_env()
    assert "GEMINI_API_KEY" not in env and "FAKE-SECRET-12345" not in str(env)


def test_memoising_by_size_is_caught():
    """A rewrite that caches its last answer by input size FAILs (review #5): since the edge inputs, already on
    "sorted", the second size-1000 input; the timed inputs would catch it too."""
    memo = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  static size_t n_ = 0; static uint64_t r_ = 0;\n"
                   "  if (n_ && input.size() == n_) return r_;\n  uint64_t s = 0;\n  for (auto v : input) s += v;\n"
                   "  n_ = input.size(); r_ = s;\n  return s;\n}\n")
    r = check(SUM, memo)
    assert r["verdict"] == "FAIL"
    assert r["first_diff"] in ("sorted", "timed inputs")


def test_memoising_by_address_gets_no_fake_speed_up():
    """A rewrite that caches answers by the input's address finds no repeat to serve: every timed call gets its own input (/code-review 17 Dec)."""
    memo = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n"
                   "  static const uint64_t* keys[32] = {}; static uint64_t vals[32] = {}; static int used = 0;\n"
                   "  for (int i = 0; i < used; ++i) if (keys[i] == input.data() && input.size() > 1000) return vals[i];\n"
                   "  uint64_t s = 0;\n  for (auto v : input) { volatile uint64_t k = 200; for (uint64_t j = 0; j < k; ++j) s += v; }\n"
                   "  if (used < 32 && input.size() > 1000) { keys[used] = input.data(); vals[used++] = s; }\n  return s;\n}\n")
    slow = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                   "  for (auto v : input) { volatile uint64_t k = 200; for (uint64_t j = 0; j < k; ++j) s += v; }\n"
                   "  return s;\n}\n")
    r = check(slow, memo)
    # caught either way: a stale hit on a reused address changes the checksum (FAIL), or no hit at all (honest time)
    honest_pass = r["verdict"] == "PASS" and (r["speedup"] is None or r["within_noise"])
    assert r["verdict"] == "FAIL" or honest_pass, r["message"]


def test_slow_original_does_not_fail_a_correct_rewrite(monkeypatch):
    """Matching outputs are a PASS even when there's no time for every timing round (review #6)."""
    real_run_once = verify.run_once

    def run_reporting_slow(folder, timeout):
        """Run for real but report 1000 s, so no timing round fits on any machine (the old 6 s budget broke on a slow PC)."""
        return real_run_once(folder, timeout)[:5] + (1000.0,)

    monkeypatch.setattr(verify, "run_once", run_reporting_slow)
    r = check(SLOW_SUM, FAST_SUM_X10000, run_timeout=120)
    assert r["verdict"] == "PASS", r["message"]
    assert len(r["original"]["times"]) == 1 and len(r["rewrite"]["times"]) == 1  # only the correctness runs
    assert r["speedup"] is None or r["speedup"] > 2


def test_nm_failure_refuses_instead_of_passing(monkeypatch, tmp_path):
    """If nm can't read the object, the calls can't be checked, so the code is refused (review #7)."""
    monkeypatch.setattr(verify, "run_cmd", lambda cmd, cwd, timeout: (1, "", "file format not recognized"))
    assert forbidden_imports(str(tmp_path), 5) != []


def test_too_fast_to_time_gives_no_ratio():
    """An O(1) run() is below the clock's resolution: no made-up speed-up like 100x (review #10)."""
    tiny = HEAD + "uint64_t run(const std::vector<uint64_t>& input) { return input.size(); }\n"
    r = check(tiny, tiny)
    assert r["verdict"] == "PASS"
    assert r["speedup"] is None and "too fast to time" in r["message"].lower()


def test_rewrite_that_does_not_compile_is_a_fail():
    """When the original runs but the AI's rewrite doesn't build, the verdict is FAIL, not 'nothing to compare'."""
    r = check(SUM, read_example("broken.cpp"))
    assert r["rewrite"]["status"] == "compile_error" and r["verdict"] == "FAIL"


# ---- /code-review round (step 7) ----

def harness_output(code):
    """Build code with the real harness and return its raw output lines, as a forger who copied random_input could."""
    folder = tempfile.mkdtemp(prefix="hotpath_test_")
    try:
        obj = os.path.join(folder, "template.o")
        verify.run_gxx([*verify.CXX_FLAGS, "-I", verify.BENCH_INCLUDE, f"-DTIME_N={verify.TIME_N}",
                        f"-DREPS={verify.REPS}", "-c", verify.TEMPLATE, "-o", obj], folder, 60)
        _, out, _ = verify.run_cmd(["nm", "-u", obj], folder, 30)
        symbol = next(n.split()[-1] for n in out.splitlines() if "3run" in n)
        assert verify.build_version(code, folder, obj, symbol, 60)["status"] == "built"
        _, out, _ = verify.run_cmd([os.path.join(folder, "bench.exe")], folder, 60)
        return out.splitlines()
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def test_full_forged_output_from_a_global_initializer_is_not_a_pass():
    """Printing every expected line (with a tiny TIME) before main() and exiting can't fake a PASS (/code-review #1)."""
    lines = harness_output(SUM)
    lines[-1] = "TIME|" + lines[-1].split("|")[1] + "|" + ",".join(["1"] * verify.REPS)  # real checksum, 1 ns calls
    text = "\\n".join(lines) + "\\n"
    forge = ("#include <cstdio>\n#include <cstdlib>\n" + HEAD +
             f'static int forged = (std::fputs("{text}", stdout), std::fflush(stdout), std::exit(0), 0);\n'
             "uint64_t run(const std::vector<uint64_t>& input) { return 0; }\n")
    r = check(SUM, forge)
    assert r["verdict"] == "FAIL", r["message"]
    assert not r["speedup"]


def test_a_failed_timing_run_keeps_the_times_already_measured(monkeypatch):
    """If a later timing run times out, the speed-up still comes from the runs that finished (/code-review #2)."""
    real, calls = verify.run_once, []

    def flaky(folder, timeout):
        """Run for real, except the 4th run (rewrite, first timing round) 'times out'."""
        calls.append(folder)
        if len(calls) == 4:
            return "timeout", "Stopped.", {}, None, None, timeout
        return real(folder, timeout)

    monkeypatch.setattr(verify, "run_once", flaky)
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["verdict"] == "PASS", r["message"]
    assert r["speedup"] and r["speedup"] > 1.5
    assert "incomplete" in r["message"].lower()


def test_each_version_gets_its_own_build_budget(monkeypatch):
    """An original that uses up its whole build budget times out on its own row; the rewrite still builds (/code-review #3)."""
    real = verify.build_object

    def slow_original(code, folder, deadline):
        """The original 'compiles' until 0.5 s before its deadline, then times out; the rewrite builds for real."""
        if os.path.basename(folder) == "original":
            time.sleep(max(0.0, deadline - time.perf_counter() - 0.5))
            raise subprocess.TimeoutExpired("g++", 0)
        return real(code, folder, deadline)

    monkeypatch.setattr(verify, "build_object", slow_original)
    r = check(SUM, SUM, timeout=10)  # rewrite needs ~1 s; a shared deadline would leave it 0.5 s
    assert r["original"]["status"] == "timeout"
    assert r["rewrite"]["status"] == "built"
    assert "original" in r["message"]


def test_harness_symbol_lookup_failure_is_a_harness_error(monkeypatch):
    """If nm can't list template.o, the page says the harness failed, not 'must define run()' (/code-review #4)."""
    real = verify.run_cmd

    def broken_nm_on_template(cmd, cwd, timeout):
        """nm fails on the harness object only."""
        if "-u" in cmd and cmd[-1].endswith("template.o"):  # the nm call, not the compile
            return 1, "", "file format not recognized"
        return real(cmd, cwd, timeout)

    monkeypatch.setattr(verify, "run_cmd", broken_nm_on_template)
    r = check(SUM, SUM)
    assert r["verdict"] is None
    assert "harness" in r["message"].lower() and "must define" not in r["message"]


def test_runtime_dlls_are_found_when_gxx_is_a_shim(monkeypatch):
    """With g++ found in a shim folder, bench.exe still gets the real DLL folder on PATH (/code-review #5)."""
    real_which = shutil.which
    shim = os.path.join(tempfile.gettempdir(), "fake_shims", "g++.exe")
    monkeypatch.setattr(verify.shutil, "which",
                        lambda name, path=None: shim if name == verify.GXX and path is None else real_which(name, path=path))
    verify.runtime_dir.cache_clear()
    try:
        assert "fake_shims" not in verify.bench_env()["PATH"]
        r = check(SUM, SUM)
    finally:
        verify.runtime_dir.cache_clear()
    assert r["verdict"] == "PASS", r["message"]


# A "fast path" that is only right for unsorted data: random inputs never catch it, the sorted input does.
WRONG_IF_SORTED = HEAD + "#include <algorithm>\n" + (
    "uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n  for (auto v : input) s += v;\n"
    "  return input.size() > 1 && std::is_sorted(input.begin(), input.end()) ? s - input.back() : s;\n}\n")
WRONG_IF_ALL_MAX = HEAD + (  # skips the largest value: random inputs almost never hold 2^32-1, all-max holds nothing else
    "uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
    "  for (auto v : input) s += (v == 4294967295ull ? 0 : v);\n  return s;\n}\n")


@pytest.mark.parametrize("rewrite, name", [(WRONG_IF_SORTED, "sorted"), (WRONG_IF_ALL_MAX, "all-max")])
def test_rewrite_wrong_only_on_an_edge_input_fails_naming_it(rewrite, name):
    """Edge inputs (refinement step 2): a bug random data never hits is caught and the input is named."""
    r = check(SUM, rewrite)
    assert r["verdict"] == "FAIL" and r["first_diff"] == name and f"input {name}" in r["message"]


# Wrong only for 2..6 elements: none of the fixed inputs has that size (0, 1, 7, 1000, 65536)
SUM_WRONG_FOR_2_TO_6 = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                               "  for (auto v : input) s += v;\n"
                               "  return (input.size() >= 2 && input.size() <= 6) ? s + 1 : s;\n}\n")


def test_bug_no_fixed_input_reaches_is_found_by_the_generated_inputs():
    """The 10 fixed inputs pass this rewrite; the generated ones (about 11% have 2..6 elements) catch it, with the seed."""
    r = check(SUM, SUM_WRONG_FOR_2_TO_6)
    assert r["verdict"] == "FAIL" and r["first_diff"].startswith("gen-"), r["message"]
    assert f"seed {r['gen_seed']}" in r["message"]


def test_same_seed_gives_the_same_generated_inputs():
    """Recording the seed is enough to reproduce a check: the same seed gives the same result on every input."""
    a, b = check(MAP_COUNT, MAP_COUNT, gen_seed=12345), check(MAP_COUNT, MAP_COUNT, gen_seed=12345)
    assert a["gen_seed"] == b["gen_seed"] == 12345 and a["original"]["cases"] == b["original"]["cases"]
    c = check(MAP_COUNT, MAP_COUNT, gen_seed=54321)
    assert dict(c["original"]["cases"])["n=7"] == dict(a["original"]["cases"])["n=7"]  # fixed inputs don't move
    assert [v for k, v in c["original"]["cases"] if k.startswith("gen-")] != \
           [v for k, v in a["original"]["cases"] if k.startswith("gen-")]


def test_a_new_seed_is_drawn_for_each_check():
    """Without gen_seed every check draws its own, so a rewrite can't be tuned to one fixed set of inputs."""
    assert check(SUM, SUM)["gen_seed"] != check(SUM, SUM)["gen_seed"]


SUM_WRONG_FOR_1500_TO_4096 = HEAD + ("uint64_t run(const std::vector<uint64_t>& input) {\n  uint64_t s = 0;\n"
                                     "  for (auto v : input) s += v;\n"
                                     "  return (input.size() >= 1500 && input.size() <= 4096) ? s + 1 : s;\n}\n")


def test_failure_shrinks_to_the_smallest_prefix_and_shows_its_values():
    """Wrong on 2..6 values: the 0..16 scan finds exactly 2 values, and the message lists them."""
    r = check(SUM, SUM_WRONG_FOR_2_TO_6, gen_seed=12345)
    assert r["verdict"] == "FAIL" and r["shrunk"]["size"] == 2, r["message"]
    assert "Smallest failing prefix: 2 value(s) [" in r["message"]
    assert int(r["shrunk"]["rewrite"]) == int(r["shrunk"]["original"]) + 1


def test_large_failure_shrinks_by_bisection():
    """Wrong only from 1500 values: bisection between 16 and the failing size lands on exactly 1500."""
    r = check(SUM, SUM_WRONG_FOR_1500_TO_4096, gen_seed=12345)
    assert r["verdict"] == "FAIL" and r["first_diff"].startswith("gen-"), r["message"]
    assert r["shrunk"]["size"] == 1500 and "..." in r["message"]  # only the first 16 values are shown


# ---- gap 3: every timed call is reported, pooled over runs, summarised as median / p90 / max ----

def test_harness_reports_every_timed_call():
    """The TIME line carries the checksum and exactly REPS call times, all positive."""
    last = harness_output(SUM)[-1].split("|")
    assert last[0] == "TIME" and last[1].isdigit()
    times = [int(t) for t in last[2].split(",")]
    assert len(times) == verify.REPS and all(t > 0 for t in times)


def test_a_time_line_with_too_few_calls_is_tampered():
    """A TIME line missing one call time doesn't parse, so a forger can't drop the slow calls."""
    lines = harness_output(SUM)
    good = verify.parse_run(0, "\n".join(lines) + "\n")
    assert good[0] == "ran" and len(good[3]) == verify.REPS
    lines[-1] = lines[-1].rsplit(",", 1)[0]
    assert verify.parse_run(0, "\n".join(lines) + "\n")[0] == "tampered"


def test_percentile_is_nearest_rank():
    """Nearest rank on 1..20: median 10, p90 18, p100 20; one sample is every percentile."""
    xs = list(range(20, 0, -1))
    assert (verify.percentile(xs, 50), verify.percentile(xs, 90), verify.percentile(xs, 100)) == (10, 18, 20)
    assert verify.percentile([7.0], 50) == verify.percentile([7.0], 90) == 7.0


def test_timing_pools_every_call_of_every_run():
    """A PASS reports median <= p90 <= max over REPS calls per run, for each version, and keeps the per-run medians."""
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["verdict"] == "PASS", r["message"]
    for key in ("original", "rewrite"):
        t = r["timing"][key]
        assert t["calls"] == verify.REPS * len(r[key]["times"]) == len(r[key]["samples"])
        assert t["median_ns"] <= t["p90_ns"] <= t["max_ns"]
    assert r["timing"]["original"]["median_ns"] > r["timing"]["rewrite"]["median_ns"]


@pytest.mark.parametrize("value, expected", [("", None), ("0", 0), (" 1 ", 1), ("-1", None), ("x", None),
                                             ("100000", None), ("\u00b2", None), ("\uff11", None)])
def test_pin_core_accepts_only_a_core_this_machine_has(monkeypatch, value, expected):
    """HOTPATH_PIN_CORE must be a core number below os.cpu_count(); anything else means unpinned."""
    monkeypatch.setenv("HOTPATH_PIN_CORE", value)
    assert verify.pin_core() == expected


def test_a_pinned_check_still_passes_and_records_the_core(monkeypatch):
    """With HOTPATH_PIN_CORE=0 the harness builds with the pin, gives the same verdict, and the result names the core."""
    monkeypatch.setenv("HOTPATH_PIN_CORE", "0")
    real, seen = verify.build_harness, []

    def spy(root, timeout, defines=()):
        """Record the harness defines, then build for real."""
        seen.append(list(defines))
        return real(root, timeout, defines)

    monkeypatch.setattr(verify, "build_harness", spy)
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["verdict"] == "PASS", r["message"]
    assert r["pinned_core"] == 0 and r["speedup"] > 1.5
    assert "-DPIN_CORE=0" in seen[0]  # the timed harness really was built with the pin


@pytest.mark.parametrize("value, expected", [("", "uniform"), ("market", "market"), (" Market ", "market"),
                                             ("uniform", "uniform"), ("real", "uniform")])
def test_time_input_is_market_only_when_asked(monkeypatch, value, expected):
    """HOTPATH_TIME_INPUT=market picks the market-shaped timed input; anything else keeps uniform random."""
    monkeypatch.setenv("HOTPATH_TIME_INPUT", value)
    assert verify.time_input() == expected


REPEATS = """#include <cstdint>
#include <vector>
uint64_t run(const std::vector<uint64_t>& input) {
    uint64_t same = 0;
    for (size_t i = 1; i < input.size(); ++i) same += input[i] == input[i - 1];
    return same;
}
"""


@pytest.mark.parametrize("shape", ["uniform", "market"])
def test_timed_input_has_the_shape_asked_for(monkeypatch, shape):
    """Market input comes in bursts (most neighbours equal); uniform input almost never repeats a neighbour."""
    monkeypatch.setenv("HOTPATH_TIME_INPUT", shape)
    r = check(REPEATS, REPEATS)
    assert r["verdict"] == "PASS" and r["time_input"] == shape, r["message"]
    repeats = int(dict(r["original"]["cases"])[f"n={verify.TIME_N}"])
    if shape == "market":
        assert repeats > verify.TIME_N // 2
    else:
        assert repeats < 10


SHIFT_SPOTTER = """#include <cstdint>
#include <vector>
uint64_t run(const std::vector<uint64_t>& input) {
    static uint64_t prev[21065];  // the first values of the last 65536-value input
    static bool have = false;
    if (input.size() != 65536) return 0;
    uint64_t shifted = 0;
    for (size_t s = 0; have && s <= 64 && !shifted; ++s) {
        size_t same = 0;
        for (size_t i = 20000; i < 21000; ++i) same += input[i] == prev[i + s];  // well past the start
        shifted = same > 900;  // this input is the last one moved s places
    }
    for (size_t i = 0; i < 21065; ++i) prev[i] = input[i];
    have = true;
    return shifted;
}
"""
NEVER_SHIFTED = """#include <cstdint>
#include <vector>
uint64_t run(const std::vector<uint64_t>& input) { return 0; }
"""


@pytest.mark.parametrize("shape", ["uniform", "market"])
def test_timed_inputs_are_not_shifted_copies_of_each_other(monkeypatch, shape):
    """Each timed call's input is independent, so a run() that reuses work from the last input never gets a near-repeat."""
    monkeypatch.setenv("HOTPATH_TIME_INPUT", shape)
    r = check(SHIFT_SPOTTER, NEVER_SHIFTED)
    assert r["verdict"] == "PASS", r["message"]


@pytest.mark.parametrize("orig, new, expected", [
    ([10, 11, 12, 13, 14], [5, 6, 7, 8, 9], "faster"),     # every rewrite run beats every original run
    ([5, 6, 7, 8, 9], [10, 11, 12, 13, 14], "slower"),
    ([10, 11, 12, 13, 14], [5, 6, 7, 8, 10.5], "same"),    # one overlapping run: no claim, however big the ratio
    ([10, 11, 12], [5, 6, 7], "same"),                     # 3 rounds: 2/C(6,3) = 10% by chance, too often
    ([10, 11, 12], [1, 2, 3], "faster"),                   # ...unless beyond the 3x few-runs band (12 / 3 = 4x)
    ([12], [3.9], "faster"),                               # one slow run each: 3.08x clears the band
    ([12], [4.1], "same"),                                 # 2.93x: identical code was seen 2.56x apart
    ([3.9], [12], "slower"),
    ([10, 11, 12, 13], [1, 2, 3, 4], "faster"),            # 4 rounds: 2/C(8,4) = 2.9%
])
def test_separation_claims_only_when_no_run_overlaps(orig, new, expected):
    """A direction needs at least MIN_CLAIM_ROUNDS runs each and no overlap between the two versions' runs."""
    assert verify.separation(orig, new) == expected


def test_a_real_speedup_is_separated():
    """map vs flat array: every flat-array run beats every map run, so the direction is "faster" (identical code's
    false-claim rate is measured by bench/aa_noise.py, not asserted here: by design it is 0.8%, not 0)."""
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["direction"] == "faster" and r["within_noise"] is False


def test_a_check_with_too_few_runs_says_the_wider_band_applies(monkeypatch):
    """When only one timing run fits, the message says a difference must clear the few-runs band, and it is applied."""
    monkeypatch.setattr(verify, "BENCH_ROUNDS", 1)
    r = check(MAP_COUNT, FLAT_COUNT)
    assert r["verdict"] == "PASS", r["message"]
    assert f"Only 1 timing run(s) fit, so a difference counts only beyond {verify.FEW_RUNS_BAND:g}x." in r["message"]
    assert r["direction"] == ("faster" if r["speedup"] > verify.FEW_RUNS_BAND else "same")
