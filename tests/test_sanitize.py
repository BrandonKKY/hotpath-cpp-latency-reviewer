"""Tests for the sanitizer stage of verify.check: ASan/UBSan builds by Linux g++ (WSL on Windows)."""

import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import verify  # noqa: E402
from verify import check, is_allowed, sanitize, sanitize_verdict, sanitizer_report, to_wsl_path  # noqa: E402

HEAD = "#include <cstdint>\n#include <vector>\nuint64_t run(const std::vector<uint64_t>& input) {\n"
SUM = HEAD + "    uint64_t total = 0;\n    for (uint64_t v : input) total += v;\n    return total;\n}\n"
U32 = HEAD + "    uint32_t acc = 0;\n    for (uint64_t v : input) acc += static_cast<uint32_t>(v & 0x7FFFFFFF);\n    return acc;\n}\n"
# Same output as U32 on x86 (int32 wraps), but signed overflow is undefined behaviour
I32 = HEAD + "    int32_t acc = 0;\n    for (uint64_t v : input) acc += static_cast<int32_t>(v & 0x7FFFFFFF);\n" \
             "    return static_cast<uint32_t>(acc);\n}\n"
# Same output as SUM, but the last iteration reads one element past the end (volatile, so it isn't removed)
SUM_READS_PAST_END = HEAD + ("    uint64_t total = 0;\n    const uint64_t* p = input.data();\n"
                             "    for (size_t i = 0; i < input.size(); ++i) {\n"
                             "        volatile uint64_t next = p[i + 1];\n        (void)next;\n        total += p[i];\n    }\n"
                             "    return total;\n}\n")
# Only Linux takes this branch, so the Windows allow-list check never sees std::system
LINUX_ONLY_SHELL = "#include <cstdlib>\n" + HEAD + "    uint64_t total = 0;\n    for (uint64_t v : input) total += v;\n" \
                   "#ifdef __linux__\n    total += std::system(\"true\") * 0;\n#endif\n    return total;\n}\n"


def sanitizers_available():
    """Return True if the sanitizer stage can run here (WSL with the distro on Windows, g++ on Linux)."""
    old = verify.SANITIZE
    verify.SANITIZE = True
    try:
        return sanitize(SUM, SUM)["status"] == "ran"
    finally:
        verify.SANITIZE = old


needs_sanitizers = pytest.mark.skipif(shutil.which(verify.GXX) is None or not sanitizers_available(),
                                      reason="no Linux g++ with ASan/UBSan here (WSL distro missing?)")


@pytest.fixture
def sanitizers_on(monkeypatch):
    """Turn the stage back on for one test (conftest turns it off for speed)."""
    monkeypatch.setattr(verify, "SANITIZE", True)


@needs_sanitizers
def test_signed_overflow_with_the_same_output_fails(sanitizers_on):
    """MinGW alone passes this rewrite (int32 wraps); UBSan names the overflow and its line."""
    r = check(U32, I32)
    assert r["verdict"] == "FAIL" and r["first_diff"] == "sanitizers", r["message"]
    assert "signed integer overflow" in r["message"] and "snippet line 5" in r["message"]
    assert r["speedup"] is None  # a failed rewrite isn't timed


# Overflow only when most neighbours are equal (market-shaped timed input), never on uniform or the 110 checks
BURSTY = ("    size_t same = 0;\n    for (size_t i = 1; i < input.size(); ++i) same += input[i] == input[i - 1];\n"
          "    volatile int32_t top = 2147483647;\n")
U32_BURST = HEAD + BURSTY + ("    uint32_t acc = static_cast<uint32_t>(top);\n"
                             "    if (input.size() == 65536 && same > input.size() / 2) acc += 1;\n    return acc;\n}\n")
I32_BURST = HEAD + BURSTY + ("    int32_t acc = top;\n"
                             "    if (input.size() == 65536 && same > input.size() / 2) acc += 1;\n"
                             "    return static_cast<uint32_t>(acc);\n}\n")


@needs_sanitizers
def test_sanitizers_run_on_the_market_input_the_rewrite_was_judged_on(sanitizers_on, monkeypatch):
    """With HOTPATH_TIME_INPUT=market the sanitizer build times the same market input, so its UB is caught there too."""
    monkeypatch.setenv("HOTPATH_TIME_INPUT", "market")
    r = check(U32_BURST, I32_BURST)
    assert r["verdict"] == "FAIL" and r["first_diff"] == "sanitizers", r["message"]
    assert "signed integer overflow" in r["message"]


@needs_sanitizers
def test_read_past_the_end_with_the_same_output_fails(sanitizers_on):
    """A heap read one past the end doesn't change the answer, so only ASan catches it."""
    r = check(SUM, SUM_READS_PAST_END)
    assert r["verdict"] == "FAIL" and "heap-buffer-overflow" in r["message"], r["message"]


@needs_sanitizers
def test_clean_rewrite_of_a_buggy_original_passes_and_says_why(sanitizers_on):
    """Only the rewrite's bugs fail it; the original's bug is reported as fixed."""
    r = check(I32, U32)
    assert r["verdict"] == "PASS", r["message"]
    assert "ASan/UBSan: clean" in r["message"] and "original has a bug" in r["message"]


@needs_sanitizers
def test_linux_only_branch_is_refused_by_the_allow_list_too(sanitizers_on):
    """The Linux build gets the same call check: std::system behind #ifdef __linux__ fails, it isn't run."""
    r = check(SUM, LINUX_ONLY_SHELL)
    assert r["verdict"] == "FAIL" and "refused" in r["message"], r["message"]
    assert r["sanitizers"]["rewrite"]["status"] == "refused"


def test_missing_distro_is_said_not_hidden(sanitizers_on, monkeypatch):
    """With no such WSL distro the check still runs on MinGW, and the message says the sanitizers didn't."""
    if os.name != "nt":
        pytest.skip("WSL distros exist only on Windows")
    monkeypatch.setattr(verify, "WSL_DISTRO", "NoSuchDistro")
    r = check(SUM, SUM)
    assert r["verdict"] == "PASS" and "Sanitizers not run" in r["message"]


def test_stage_turned_off_says_so():
    """HOTPATH_SANITIZE=0 (conftest's default for tests) skips the stage visibly."""
    assert sanitize(SUM, SUM) == {"status": "skipped", "reason": "turned off (HOTPATH_SANITIZE=0)"}
    assert "Sanitizers not run" in sanitize_verdict(sanitize(SUM, SUM))[1]


@pytest.mark.parametrize("status", ["crashed", "timeout", "tampered", "refused", "sanitizer_error"])
def test_rewrite_bugs_in_the_linux_build_fail_it(status):
    """A crash, hang, forged output, forbidden call or sanitizer report in the sanitizer build fails the rewrite."""
    san = {"status": "ran", "original": {"status": "clean", "report": ""}, "rewrite": {"status": status, "report": "x"}}
    assert sanitize_verdict(san)[0].startswith("FAIL")


def test_linux_compile_error_is_a_note_not_a_failure():
    """g++ 13 in WSL may lack a feature MinGW g++ 16 has; that isn't a bug in the rewrite, so it's only noted."""
    san = {"status": "ran", "original": {"status": "clean", "report": ""},
           "rewrite": {"status": "compile_error", "report": "error: 'std::print' is not a member"}}
    fail, note = sanitize_verdict(san)
    assert fail == "" and "couldn't check" in note


def test_report_drops_addresses_and_keeps_the_snippet_line():
    """Addresses change every run; the kind of bug and the snippet line are what the page shows."""
    err = ("==813==ERROR: AddressSanitizer: heap-buffer-overflow on address 0x502000000018 at pc 0x61c6 bp 0x7ff\n"
           "    #0 0x61c6eead65df in run(std::vector<unsigned long> const&) /tmp/x/snippet.cpp:7\n")
    assert sanitizer_report(err) == "ERROR: AddressSanitizer: heap-buffer-overflow (snippet line 7)"
    assert sanitizer_report("nothing here") == ""


@pytest.mark.parametrize("name, allowed", [("__asan_report_load8", True), ("__ubsan_handle_add_overflow_abort", True),
                                           ("__isoc23_strtol", True), ("system", False), ("fork", False),
                                           ("__asanx", False)])
def test_linux_allow_list_takes_sanitizer_hooks_but_not_system_calls(name, allowed):
    """The sanitizer hooks only report bugs; system/fork stay refused on Linux as on Windows."""
    assert is_allowed(name) is allowed


def test_windows_paths_become_wsl_paths():
    """C:\\a b\\x.cpp is /mnt/c/a b/x.cpp inside WSL (spaces kept: arguments, not a shell line)."""
    assert to_wsl_path("C:\\Users\\A B\\x.cpp") == "/mnt/c/Users/A B/x.cpp"


THROWS = "#include <stdexcept>\n" + HEAD + ("    uint64_t total = 0;\n    for (uint64_t v : input) {\n"
                                            "        try {\n            if (v % 3 == 0) throw std::invalid_argument(\"x\");\n"
                                            "            total += v;\n        } catch (const std::invalid_argument&) {\n"
                                            "            ++total;\n        }\n    }\n    return total;\n}\n")
PUSH_BACK = HEAD + ("    std::vector<uint64_t> kept;\n    for (uint64_t v : input) kept.push_back(v >> 1);\n"
                    "    uint64_t total = 0;\n    for (uint64_t k : kept) total += k;\n    return total;\n}\n")
# A weak freopen of the snippet's own: if it stayed global, the harness's redirect would do nothing and puts()
# would land among the result lines (tampered). Hidden, the real freopen sends it to /dev/null.
UNREDIRECTS_STDOUT = "#include <cstdio>\n" + ('extern "C" __attribute__((weak)) FILE* freopen(const char*, const char*, '
                                              'FILE* f) { return f; }\n') + HEAD + (
    "    std::puts(\"CASE|n=0|0\");\n    uint64_t total = 0;\n    for (uint64_t v : input) total += v;\n"
    "    return total;\n}\n")

@needs_sanitizers
@pytest.mark.parametrize("code", [THROWS, PUSH_BACK], ids=["catch-still-matches", "vector-code-links"])
def test_exceptions_and_shared_vector_code_work_in_the_linux_build(sanitizers_on, code):
    """Hiding DW.ref.* broke catch (abort) and hiding the harness's own vector code broke the link (17 Dec)."""
    san = sanitize(code, code)
    assert san["status"] == "ran" and san["rewrite"]["status"] == "clean", san


@needs_sanitizers
def test_snippets_own_weak_freopen_stays_hidden_from_the_harness(sanitizers_on):
    """Only weak symbols the harness also defines stay global; the snippet's freopen doesn't, so its puts() is muted."""
    san = sanitize(SUM, UNREDIRECTS_STDOUT)
    assert san["rewrite"]["status"] == "clean", san


def test_harness_object_is_linked_before_the_snippet(monkeypatch, tmp_path):
    """Weak symbols both define stay global on Linux; the linker keeps the FIRST copy, so template.o must come first."""
    calls = []
    monkeypatch.setattr(verify, "build_object", lambda code, folder, deadline: (True, ""))
    monkeypatch.setattr(verify, "forbidden_imports", lambda folder, timeout: [])
    monkeypatch.setattr(verify, "run_cmd", lambda *a, **k: (0, "", ""))
    monkeypatch.setattr(verify, "run_gxx", lambda args, cwd, timeout: calls.append(args) or (0, "", ""))
    verify.link_version(SUM, str(tmp_path), "TEMPLATE.o", "_Z3run", verify.time.perf_counter() + 30)
    link = calls[-1]
    assert link.index("TEMPLATE.o") < link.index("snippet.o")
