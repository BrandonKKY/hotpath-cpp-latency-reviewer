"""Offline tests for the deterministic detectors: each rule fires on its pattern and stays quiet on look-alikes."""

import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from detectors import as_findings, detect, loop_lines  # noqa: E402
from schema import CATALOG_IDS, is_grounded  # noqa: E402

HEAD = "uint64_t run(const std::vector<uint64_t>& input) {\n"


def ids(code):
    """Return the set of (pattern_id, line) the detectors report for code."""
    return {(f["pattern_id"], f["line"]) for f in detect(code)}


def test_loop_lines_cover_braced_bodies_single_line_bodies_and_next_line_bodies():
    """Lines 2-3 (braced body), 5 (body on the header) and 7 (body on the next line) run per iteration."""
    lines = ["int f() {", "  for (int i = 0; i < 3; ++i) {", "    g();", "  }", "  for (int x : v) h(x);",
             "  while (more())", "    step();", "  return 0;", "}"]
    assert loop_lines(lines) == {3, 5, 7}


@pytest.mark.parametrize("body, pattern, line", [
    ("  std::vector<uint64_t> out;\n  for (auto v : input) out.push_back(v);\n", "missing_reserve", 3),
    ("  for (auto v : input) {\n    std::vector<int> tmp;\n  }\n", "heap_alloc_in_loop", 3),
    ("  for (auto v : input) {\n    int* p = new int(1);\n  }\n", "heap_alloc_in_loop", 3),
    ("  size_t n = input.size() + 1;\n  for (auto v : input) total += v % n;\n", "expensive_division", 3),
    ("  std::map<int, int> book;\n", "node_container", 2),
    ("  std::unordered_map<int, int> counts;\n", "hash_map_misuse", 2),
    ("  std::function<int(int)> f;\n", "std_function_overhead", 2),
    ("  for (auto v : input) total += std::stoull(std::to_string(v));\n", "text_parsing", 2),
    ("  for (auto v : input) total += std::to_string(v).size();\n", "string_building", 2),
])
def test_rule_fires_on_its_pattern(body, pattern, line):
    """Each rule finds the code_smell its catalog entry describes, on the right line."""
    assert (pattern, line) in ids(HEAD + "  uint64_t total = 0;\n" * 0 + body + "  return 0;\n}\n")


def test_by_value_parameters_are_found():
    """shared_ptr and vector parameters taken by value (the e04/e10 shapes)."""
    code = ("static uint64_t f(std::shared_ptr<int> p) { return *p; }\n"
            "static uint64_t g(std::vector<uint64_t> v, size_t i) { return v[i]; }\n")
    assert {("shared_ptr_copy", 1), ("copy_by_value", 2)} <= ids(code)


@pytest.mark.parametrize("body, pattern", [
    ("  std::vector<uint64_t> out;\n  out.reserve(input.size());\n  for (auto v : input) out.push_back(v);\n",
     "missing_reserve"),                                                     # reserved before the loop
    ("  std::vector<uint64_t> out(input.size());\n  for (size_t i = 0; i < out.size(); ++i) out[i] = 1;\n",
     "missing_reserve"),                                                     # sized up front, no push_back
    ("  for (auto v : input) total += v % 2;\n", "expensive_division"),      # literal divisor: a shift/mask
    ("  constexpr uint64_t K = 64;\n  for (auto v : input) total += v % K;\n", "expensive_division"),  # constant
    ("  // for (auto v : input) std::vector<int> tmp;\n", "heap_alloc_in_loop"),  # loop in a comment
    ("  std::vector<int> once;\n  for (auto v : input) total += v;\n", "heap_alloc_in_loop"),  # outside the loop
    ("  std::string label = std::to_string(input.size());\n", "string_building"),  # once, not per element
    ("  std::unordered_map<int, int> counts;\n  counts.reserve(4096);\n", "hash_map_misuse"),  # reserved
    ("  if (input.empty()) throw std::invalid_argument(\"empty\");\n", "exceptions_on_hot_path"),  # once, at entry
])
def test_rule_stays_quiet_on_a_look_alike(body, pattern):
    """Adversarial: code that looks like the pattern but isn't the problem gives no finding for it."""
    code = HEAD + "  uint64_t total = 0;\n" + body + "  return total;\n}\n"
    assert pattern not in {pid for pid, _ in ids(code)}


def test_throw_in_a_helper_called_per_element_is_found():
    """e08's shape: the throw sits in a helper, not lexically in run()'s loop."""
    code = ("static uint64_t checked(uint64_t v) {\n  if (v == 0) throw std::invalid_argument(\"zero\");\n"
            "  return v;\n}\n" + HEAD + "  uint64_t t = 0;\n  for (auto v : input) t += checked(v);\n  return t;\n}\n")
    assert ("exceptions_on_hot_path", 2) in ids(code)


def test_findings_are_valid_and_grounded():
    """Detector findings use catalog ids, quote their own line, and pass the same grounding check as the model's."""
    code = HEAD + "  std::map<int, int> book;\n  for (auto v : input) book[v % 7] += 1;\n  return book.size();\n}\n"
    found = as_findings(detect(code))
    assert found and all(f["pattern_id"] in CATALOG_IDS and f["source"] == "detector" for f in found)
    assert all(is_grounded(f, code) for f in found)


def test_loop_lines_cover_allman_braces_and_multi_line_headers():
    """Brace on its own line (lines 4-5 inside) and a header over two lines (line 8 inside); line 10 is after both."""
    lines = ["int f() {", "  for (int i = 0; i < n; ++i)", "  {", "    g(i);", "    h(i);", "  }",
             "  for (size_t i = 0;", "       i < n; ++i) {", "    k(i);", "  }", "  return 0;", "}"]
    assert loop_lines(lines) == {4, 5, 9}


def test_allman_loop_body_is_checked():
    """The reviewer's probe: push_back and % by a variable inside an Allman-style loop are both found."""
    code = (HEAD + "  std::vector<uint64_t> out;\n  for (size_t i = 0; i < input.size(); ++i)\n  {\n"
            "    out.push_back(input[i] % input.size());\n  }\n  return out.size();\n}\n")
    assert {("missing_reserve", 5), ("expensive_division", 5)} <= ids(code)


@pytest.mark.parametrize("body, pattern", [
    ("  /* std::map<int, int> was here */\n", "node_container"),                        # block comment
    ("  /* old code:\n     std::unordered_map<int, int> m;\n  */\n", "hash_map_misuse"),  # multi-line block comment
    ("  const char* msg = \"use std::function<int()> here\";\n", "std_function_overhead"),  # string literal
    ("  for (auto v : input) {\n    const std::string& k = names[v];\n  }\n", "heap_alloc_in_loop"),  # a reference
    ("  for (auto v : input) {\n    std::vector<int>::iterator it = xs.begin();\n  }\n", "heap_alloc_in_loop"),  # iterator
])
def test_comments_strings_references_and_iterators_are_not_findings(body, pattern):
    """The reviewer's probes: none of these allocate or use the pattern, so none is reported."""
    assert pattern not in {pid for pid, _ in ids(HEAD + body + "  return 0;\n}\n")}


def test_strip_non_code_keeps_line_numbers():
    """A block comment over 3 lines leaves 3 lines, so findings after it keep their line numbers."""
    from detectors import strip_non_code
    code = "a;\n/* x\n y\n z */\nb; // c\ns = \"q\\\"r\";\n"
    assert strip_non_code(code).split("\n") == ["a;", "    ", "  ", "     ", "b; ", 's = "";', ""]


def test_reviewer_runs_detector_findings_through_the_evidence_and_keyword_checks():
    """Every detector finding the review adds has passed drop_reason, the same check the model's findings get."""
    from reviewer import detector_findings, drop_reason
    code = HEAD + "  std::vector<uint64_t> out;\n  for (auto v : input) out.push_back(v % input.size());\n  return 0;\n}\n"
    found = detector_findings(code, [])
    assert found and all(drop_reason(f, code) == "" for f in found)


def test_run_lines_start_at_the_definition_not_a_forward_declaration():
    """With run() declared on line 1, the helper (lines 2-4) is outside run() and its throw is found."""
    from detectors import run_lines
    code = ("uint64_t run(const std::vector<uint64_t>& input);\n"
            "static uint64_t checked(uint64_t v) {\n  if (v == 0) throw std::invalid_argument(\"zero\");\n"
            "  return v;\n}\n" + HEAD + "  uint64_t t = 0;\n  for (auto v : input) t += checked(v);\n  return t;\n}\n")
    assert run_lines(code.splitlines()) == set(range(6, 11))
    assert ("exceptions_on_hot_path", 3) in ids(code)


def test_run_lines_handle_a_brace_on_the_next_line():
    """`run(...)` then `{` on its own line: the body runs to the matching `}`."""
    from detectors import run_lines
    lines = ["uint64_t run(const std::vector<uint64_t>& input)", "{", "  return 0;", "}", "int after() { return 1; }"]
    assert run_lines(lines) == {1, 2, 3, 4}


@pytest.mark.parametrize("signature, found", [
    ("static uint64_t f(int k, std::string s) { return k + s.size(); }", True),            # later parameter
    ("static void g(std::vector<std::pair<int, int>> v) { (void)v; }", True),               # comma in the template
    ("static uint64_t h(const std::vector<uint64_t>& v, size_t i) { return v[i]; }", False),  # by reference
    ("static uint64_t c(int k) { uint64_t t = 0; for (std::string s : names) t += k; return t; }", False),  # range-for
])
def test_copy_by_value_in_any_parameter_position(signature, found):
    """The reviewer's probes: a by-value vector/string parameter anywhere in the list, and only that."""
    assert (("copy_by_value", 1) in ids(signature + "\n")) == found


def test_run_with_a_space_before_the_paren_is_not_a_copy():
    """`run (std::vector<uint64_t> input)` is the harness's entry point, written with a space: not reported."""
    assert "copy_by_value" not in {pid for pid, _ in ids("uint64_t run (std::vector<uint64_t> input) { return 0; }\n")}


@pytest.mark.parametrize("statement, found", [
    ("h %= bucket_count;", True),                    # compound modulo by a variable
    ("h /= divisor;", True),                         # compound division by a variable
    ("t += bytes / sizeof(uint64_t);", False),       # folds to a shift
    ("t += bytes % alignof(uint64_t);", False),      # folds to a mask
])
def test_division_by_a_variable_including_compound_forms(statement, found):
    """The reviewer's probes: %= and /= by a variable count; sizeof/alignof divisors don't."""
    code = (HEAD + "  uint64_t t = 0, h = 1, bytes = 64, bucket_count = input.size() + 1, divisor = 3;\n"
            "  for (auto v : input) {\n    " + statement + "\n  }\n  return t + h;\n}\n")
    assert (("expensive_division", 4) in ids(code)) == found


def found_in(body, pattern, prelude=""):
    """Return the lines where pattern is reported for prelude + a run() with this body."""
    code = prelude + HEAD + "  uint64_t total = 0;\n" + body + "  return total;\n}\n"
    return {line for pid, line in ids(code) if pid == pattern}


@pytest.mark.parametrize("body, line", [
    ("  for (auto v : input) {\n    std::cout << v << '\\n';\n  }\n", 4),                 # cout per element
    ("  for (auto v : input) std::printf(\"%llu\\n\", (unsigned long long)v);\n", 3),   # printf on the header line
    ("  for (auto v : input) {\n    total += v;\n    std::cerr << total << std::endl;\n  }\n", 5),  # cerr + endl
])
def test_logging_in_a_loop_is_found(body, line):
    """std::cout / printf / std::cerr run once per element: the logging_on_hot_path line is reported."""
    assert found_in(body, "logging_on_hot_path") == {line}


@pytest.mark.parametrize("body", [
    "  std::printf(\"%zu items\\n\", input.size());\n  for (auto v : input) total += v;\n",   # once, outside the loop
    "  for (auto v : input) {\n    // std::cout << v;\n    total += v;\n  }\n",              # in a comment
    "  for (auto v : input) {\n    total += v; const char* s = \"printf(x) std::cout\";\n  }\n",  # in a string
    "  for (auto v : input) total += my_printf_counter(v) + logger.printf_count;\n",          # similar names
    "  for (auto v : input) {\n    if (v == 0) {\n      std::fprintf(stderr, \"zero\\n\");\n      return 0;\n    }\n  }\n",  # exits: once
    "  for (auto v : input) {\n    if (v == 0) [[unlikely]] std::cerr << \"zero\";\n    total += v;\n  }\n",  # marked cold
    "  for (auto v : input) total += std::snprintf(nullptr, 0, \"%d\", int(v));\n",           # formatting, no output
])
def test_logging_look_alikes_are_not_found(body):
    """Adversarial: a log outside the loop, in a comment or string, a similar name, or on an exit/cold path."""
    assert found_in(body, "logging_on_hot_path") == set()


@pytest.mark.parametrize("body, pattern", [
    ("  for (auto v : input) {\n    std::cout << v << '\\n';\n  }\n", "logging_on_hot_path"),
    ("  for (auto v : input) total += v + static_cast<uint64_t>(time(nullptr));\n", "syscall_on_hot_path"),
    ("  for (float p : prices) {\n    float q = p * 1.1;\n    total += static_cast<uint64_t>(q);\n  }\n", "float_double_mixing"),
    ("  for (unsigned i = 0; i < input.size(); ++i) total += input[i];\n", "signed_vs_unsigned"),
    ("  for (auto& s : shapes) total += s->area(3);\n", "compile_time_dispatch"),
])
def test_new_rules_pass_the_reviewers_evidence_and_keyword_checks(body, pattern):
    """Each newer rule's finding survives drop_reason (grounded quote, its catalog gate), so the review keeps it."""
    from reviewer import detector_findings
    code = FLOATS + SHAPES + HEAD + "  uint64_t total = 0;\n" + body + "  return total;\n}\n"
    assert pattern in {f["pattern_id"] for f in detector_findings(code, [])}


@pytest.mark.parametrize("body, line", [
    ("  for (auto v : input) {\n    auto t = std::chrono::steady_clock::now();\n    total += v + t.time_since_epoch().count();\n  }\n", 4),
    ("  for (auto v : input) total += v + static_cast<uint64_t>(time(nullptr));\n", 3),        # time() per element
    ("  for (auto v : input) {\n    if (std::getenv(\"DEBUG\")) total += v;\n  }\n", 4),          # getenv per element
    ("  for (auto v : input) {\n    total += v;\n    std::this_thread::yield();\n  }\n", 5),      # yield per element
])
def test_clock_and_os_calls_in_a_loop_are_found(body, line):
    """now(), time(), getenv() and sleep/yield in the loop: the syscall_on_hot_path line is reported."""
    assert found_in(body, "syscall_on_hot_path") == {line}


@pytest.mark.parametrize("body", [
    "  auto start = std::chrono::steady_clock::now();\n  for (auto v : input) total += v;\n"
    "  total += (std::chrono::steady_clock::now() - start).count();\n",                        # once, around the loop
    "  for (auto v : input) {\n    total += v; // time(nullptr) was here\n  }\n",                # in a comment
    "  for (auto v : input) total += v + my_time(v) + clock_ticks + order.time();\n",            # similar names, a member
    "  for (auto v : input) total += v + lifetime(v) + runtime_ns;\n",                          # names ending in time
    "  for (size_t i = 0; i < input.size(); ++i) {\n    if ((i & 1023) == 0) stamp = time(nullptr);\n"
    "    total += input[i] + stamp;\n  }\n",                                                     # sampled every 1024
])
def test_clock_and_os_call_look_alikes_are_not_found(body):
    """Adversarial: a clock read outside the loop, in a comment, a similar or member name, or a sampled read."""
    assert found_in(body, "syscall_on_hot_path", prelude="static uint64_t stamp = 0;\n") == set()


FLOATS = "static std::vector<float> prices(64, 1.0f);\nstatic double rate = 1.5;\n"


@pytest.mark.parametrize("body, line", [
    ("  for (float p : prices) {\n    float q = p * 1.1;\n    total += static_cast<uint64_t>(q);\n  }\n", 6),  # float * 1.1
    ("  for (size_t i = 0; i < prices.size(); ++i) prices[i] += 0.01;\n", 5),             # vector<float> element
    ("  float acc = 0;\n  for (auto v : input) acc += v * 1e-3;\n  total += acc;\n", 6),   # 1e-3 isn't a float
])
def test_float_combined_with_an_inexact_double_literal_is_found(body, line):
    """A float mixed with a literal float can't hold exactly (1.1, 0.01, 1e-3) is computed in double: reported."""
    assert found_in(body, "float_double_mixing", prelude=FLOATS) == {line}


@pytest.mark.parametrize("body", [
    "  for (float p : prices) total += static_cast<uint64_t>(p * 1.1f);\n",                 # suffixed: float maths
    "  for (float& p : prices) p = p * 0.5;\n",                                             # exact: g++ -O2 stays float
    "  for (auto v : input) total += static_cast<uint64_t>(rate * 1.1 * v);\n",             # all double, no float
    "  float scale = 1.1;\n  for (float p : prices) total += static_cast<uint64_t>(p * scale);\n",  # literal outside loop
    "  for (float p : prices) {\n    total += static_cast<uint64_t>(p); // p * 1.1\n  }\n",  # in a comment
    "  double my_float_rate = 2.0;\n  for (auto v : input) total += static_cast<uint64_t>(my_float_rate * 1.1 * v);\n",  # name
])
def test_float_double_look_alikes_are_not_found(body):
    """Adversarial: a suffixed or exactly representable literal, pure double maths, the literal hoisted, a comment."""
    assert found_in(body, "float_double_mixing", prelude=FLOATS) == set()


@pytest.mark.parametrize("body, line", [
    ("  for (unsigned i = 0; i < input.size(); ++i) total += input[i];\n", 3),              # 32-bit vs a 64-bit size()
    ("  uint32_t n = input.size() / 2;\n  for (uint32_t i = 0; i < n; ++i) {\n    total += input[i * 2];\n  }\n", 4),  # stride
    ("  for (unsigned int k = 0;\n       k < input.size(); ++k) total += input[k];\n", 3),   # header over two lines
])
def test_32_bit_unsigned_index_that_blocks_widening_is_found(body, line):
    """g++ -O2 re-zero-extends a 32-bit unsigned counter each pass when it meets size() or a stride: reported."""
    assert found_in(body, "signed_vs_unsigned") == {line}


@pytest.mark.parametrize("body", [
    "  for (size_t i = 0; i < input.size(); ++i) total += input[i];\n",                     # 64-bit counter
    "  for (int i = 0; i < input.size(); ++i) total += input[i];\n",                        # int: g++ widens it (no wrap)
    "  unsigned n = 8;\n  for (unsigned i = 0; i < n; ++i) total += input[i];\n",           # unsigned vs unsigned: optimal
    "  for (int i = 0; i < 8; ++i) total += input[i] * 2;\n",                               # e12's shape
    "  // for (unsigned i = 0; i < input.size(); ++i)\n  total += input.size();\n",         # in a comment
    "  for (size_t unsigned_i = 0; unsigned_i < input.size(); ++unsigned_i) total += input[unsigned_i];\n",  # a name
    "  unsigned n = 4;\n  for (unsigned i = 0; i < n; ++i) total += i;\n"
    "  for (size_t i = 0; i < n; ++i) {\n    total += input[i * 2];\n  }\n",               # stride in a later size_t loop
])
def test_unsigned_index_look_alikes_are_not_found(body):
    """Adversarial: 64-bit or int counters, unsigned vs unsigned, a comment, a similar name, another loop's stride."""
    assert found_in(body, "signed_vs_unsigned") == set()


SHAPES = ("struct Shape {\n  virtual ~Shape() = default;\n  virtual uint64_t area(uint64_t x) const = 0;\n};\n"
          "struct Sq : Shape { uint64_t area(uint64_t x) const override { return x * x; } };\n"
          "struct Tri final : Shape { uint64_t area(uint64_t x) const override { return x / 2; } };\n"
          "struct Plain { uint64_t size(uint64_t x) const { return x; } };\n"
          "static std::vector<std::unique_ptr<Shape>> shapes;\nstatic std::vector<Tri*> tris;\n")  # 9 lines


@pytest.mark.parametrize("body, line", [
    ("  for (auto& s : shapes) total += s->area(3);\n", 12),                                 # via unique_ptr<Base>
    ("  for (size_t i = 0; i < shapes.size(); ++i) {\n    total += shapes[i]->area(input[i]);\n  }\n", 13),  # indexed
])
def test_virtual_call_through_a_base_pointer_in_a_loop_is_found(body, line):
    """A virtual call per element through a base pointer stays an indirect call at -O2: reported."""
    assert found_in(body, "compile_time_dispatch", prelude=SHAPES) == {line}


@pytest.mark.parametrize("body", [
    "  total += shapes.empty() ? 0 : shapes[0]->area(1);\n  for (auto v : input) total += v;\n",  # once, outside
    "  for (auto v : input) {\n    total += v; // shapes[0]->area(v)\n  }\n",                    # in a comment
    "  Sq sq;\n  for (auto v : input) total += sq.area(v);\n",                                 # an object: devirtualised
    "  Sq sq;\n  Shape* p = &sq;\n  for (auto v : input) total += p->area(v);\n",              # known object: devirtualised
    "  for (auto* t : tris) total += t->area(5);\n",                                           # final class: devirtualised
    "  Plain pl;\n  const Plain* pp = &pl;\n  for (auto v : input) total += pp->size(v) + input.size();\n",  # not virtual
    "  for (auto& s : shapes) total += s->area_cached + my_area(s.get());\n",                 # similar names, no call
])
def test_virtual_call_look_alikes_are_not_found(body):
    """Adversarial: a call outside the loop, in a comment, on an object or a final type g++ devirtualises, non-virtual."""
    assert found_in(body, "compile_time_dispatch", prelude=SHAPES + "uint64_t my_area(Shape*);\n") == set()
