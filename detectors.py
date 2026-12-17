"""Deterministic detectors: plain-text checks that find catalog patterns the model misses (no model call)."""

import re
import struct

from schema import CATALOG, code_only

LOOP_HEAD = re.compile(r"\b(for|while)\s*\(")
# An owning container declared by value: `std::vector<int> tmp;` (not `std::string& k` or `std::vector<int>::iterator it`)
DECL = (r"std::(?:vector|string|map|set|list|multimap|multiset|unordered_map|unordered_set|function)\b"
        r"(?:\s*<[^;()&*]*>)?\s+\w+\s*(?:;|\(|\{|=)")


# A std::vector / std::string parameter taken by value, first or later, nested template args allowed;
# `const std::vector<T>& v` and `for (std::string s : xs)` don't match.
BY_VALUE = re.compile(r"[(,]\s*(?:const\s+)?std::(?:vector|string)\b(?:\s*<.*?>)?\s+\w+\s*[,)]")


# Divisors skipped: sizeof/alignof fold to a shift or mask; static_cast is usually to double (float division),
# so `x / static_cast<uint64_t>(n)` is missed, a known gap.
COMPILE_TIME = {"sizeof", "alignof", "static_cast"}

# A bare name: not part of a longer identifier, not a member (`.x` / `->x`) and not another namespace's (`foo::x`).
BARE = r"(?<![\w.:>])(?:std::)?"
LOGGING = re.compile(r"\bstd::(?:cout|cerr|clog|endl|print|println)\b|" + BARE + r"(?:printf|fprintf|puts|fputs|perror)\s*\(|"
                     r"(?<![\w.:>])(?:cout|cerr|clog)\s*<<")
SYSCALL = re.compile(r"\b\w+_clock::now\s*\(|std::this_thread::(?:sleep_for|sleep_until|yield)\b|" + BARE +
                     r"(?:time|clock|gettimeofday|clock_gettime|getenv|secure_getenv|sleep|usleep|nanosleep|sched_yield"
                     r"|fopen|fwrite|fflush|fclose)\s*\(")
# Marked rare, or sampled: `if ((i & 1023) == 0)` / `if (n % 64 == 0)` runs once every so many elements.
COLD_MARK = re.compile(r"\[\[unlikely\]\]|__builtin_expect|\bunlikely\s*\(|\bif\s*\(.*[%&][^=]*==\s*0\s*\)")
EXITS = re.compile(r"\b(?:return|break|throw|abort|exit|std::terminate)\b")

# An unsuffixed floating literal (1.1, .5, 2., 1e-3): a double. `1.1f` and `1.0L` don't match.
DOUBLE_LITERAL = re.compile(r"(?<![\w.])(?:\d+\.\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])")


def strip_non_code(code):
    """Blank out comments and string/char literals (line breaks kept), so text inside them never counts as code."""
    out, i, n = [], 0, len(code)
    while i < n:
        if code.startswith("//", i):
            end = code.find("\n", i)
            i = n if end < 0 else end
        elif code.startswith("/*", i):
            end = code.find("*/", i + 2)
            end = n if end < 0 else end + 2
            out.append("".join(ch if ch == "\n" else " " for ch in code[i:end]))  # keep the line count
            i = end
        elif code[i] in "\"'":
            quote, j = code[i], i + 1
            while j < n and code[j] not in (quote, "\n"):
                j += 2 if code[j] == "\\" else 1  # skip an escaped character
            out.append(quote + quote)
            i = j + 1
        else:
            out.append(code[i])
            i += 1
    return "".join(out)


def paren_end(code, start, depth=0):
    """Scan code from start with depth '(' already open; return (index after the closing ')', 0) or (None, depth left)."""
    for i in range(start, len(code)):
        depth += {"(": 1, ")": -1}.get(code[i], 0)
        if depth == 0:
            return i + 1, 0
    return None, depth


def loop_lines(lines):
    """Return a set of 1-based line numbers whose code runs once per loop iteration (body of a for/while).

    Handles braces on the header line or the next one (Allman style), headers over several lines, and a single
    statement on the header line or the next one.
    """
    inside, depth, loop_depths = set(), 0, []
    open_parens, waiting = 0, False  # a header's '(' still open on an earlier line; a header done, body not seen yet
    for n, raw in enumerate(lines, start=1):
        code = code_only(raw)
        text = code.strip()
        if (loop_depths or waiting) and text not in ("", "{", "}"):
            inside.add(n)
        if waiting and text:
            waiting = False
            if text.startswith("{"):
                loop_depths.append(depth + 1)  # Allman: the body's brace is on its own line
        rest = None  # the code after a loop header's closing ')' on this line, if one closes here
        if open_parens:
            end, open_parens = paren_end(code, 0, open_parens)
            rest = code[end:] if end is not None else None
        else:
            head = LOOP_HEAD.search(code)
            if head:
                end, open_parens = paren_end(code, head.end() - 1)
                rest = code[end:] if end is not None else None
        if rest is not None:
            body = rest.strip()
            if body.startswith("{"):
                loop_depths.append(depth + 1)
                if body.strip("{} ").strip():
                    inside.add(n)  # for (...) { stmt; } on one line
            elif body:
                inside.add(n)  # for (...) stmt;  the body is on the header line
            else:
                waiting = True  # the body (a brace or one statement) is on a later line
        depth += code.count("{") - code.count("}")
        while loop_depths and depth < loop_depths[-1]:
            loop_depths.pop()
    return inside


def run_lines(lines):
    """Return the 1-based line numbers of run()'s body: from its definition (top level, not a `;` declaration) to its `}`."""
    body, depth, started = set(), 0, False
    for n, raw in enumerate(lines, start=1):
        code = code_only(raw)
        head = re.search(r"\brun\s*\(", code)
        if not started and head and depth == 0:  # top level: a definition or a declaration, never a call
            end, _ = paren_end(code, head.end() - 1)
            started = end is None or not code[end:].strip().startswith(";")  # `run(...);` only declares it
        if started:
            body.add(n)
        before = depth
        depth += code.count("{") - code.count("}")
        if started and before > 0 and depth <= 0:
            break
        if started and "{" in code and depth <= 0:
            break  # a one-line definition
    return body


def cold(codes, n, in_loop):
    """Return True if line n runs at most once or rarely: it or the line before is marked unlikely or sampled, or it exits."""
    before = codes[n - 2] if n >= 2 else ""
    after = codes[n] if n < len(codes) and n + 1 in in_loop else ""  # the next statement of the same loop body
    return bool(COLD_MARK.search(codes[n - 1]) or COLD_MARK.search(before)
                or EXITS.search(codes[n - 1]) or EXITS.search(after))


def inexact_in_float(literal):
    """Return True if a double literal changes when stored as a float (1.1 does; 0.5 and 2.0 don't)."""
    value = float(literal)
    try:
        return struct.unpack("f", struct.pack("f", value))[0] != value
    except OverflowError:
        return True  # too big for a float at all


def float_names(text):
    """Return names of float variables and std::vector<float> containers, e.g. `float x`, `float& p`, `vector<float> v`."""
    return set(re.findall(r"\bfloat\s*[&*]?\s*(\w+)", text)) | set(re.findall(r"vector\s*<\s*float\s*>\s*&?\s*(\w+)", text))


def loop_text(codes, n):
    """Return (header, body) text of the for/while loop whose header starts on line n: up to its closing `}` or `;`."""
    header, depth, k = "", None, n - 1
    while k < len(codes):
        start = LOOP_HEAD.search(codes[k]).end() - 1 if depth is None else 0
        end, depth = paren_end(codes[k], start, depth or 0)
        if end is not None:
            header += codes[k][:end]
            break
        header, k = header + codes[k] + "\n", k + 1
    if k >= len(codes):
        return header, ""
    body, depth, opened = [], 0, False
    for line in [codes[k][end:]] + codes[k + 1:]:  # the rest of the header's line, then the lines after it
        body.append(line)
        depth += line.count("{") - line.count("}")
        opened = opened or "{" in line
        if (opened and depth <= 0) or (not opened and line.strip().endswith(";")):
            break  # the braced body closed, or a single statement ended
    return header, "\n".join(body)


# A 32-bit unsigned loop counter: it must wrap at 2^32, so g++ can't turn it into a 64-bit pointer bump.
U32_COUNTER = re.compile(r"\bfor\s*\(\s*(?:unsigned(?:\s+int)?|(?:std::)?uint32_t)\s+(\w+)\s*=")


def declarations(codes, name):
    """Return the lines that declare name: a type, `*` or `&` right before it (`Shape* p = ...`, `auto& s : xs`)."""
    shape = re.compile(rf"(?:[\w>]\s+|[*&]\s*)\b{re.escape(name)}\s*[=:;(){{,\[]")
    return [c for c in codes if shape.search(c)]


def devirtualised(codes, receiver, finals):
    """Return True if g++ can see the receiver's real type: it points at a known object or its type is final."""
    decls = declarations(codes, receiver)
    for d in list(decls):
        each = re.search(rf"\b{re.escape(receiver)}\s*:\s*(\w+)", d)  # range-for: also look at the container
        if each:
            decls += declarations(codes, each.group(1))
    return any(re.search(rf"\b{re.escape(receiver)}\s*=\s*&", d) for d in decls) or \
        any(re.search(rf"\b{f}\b", d) for d in decls for f in finals)


def vector_names(text):
    """Return names of std::vector variables declared without a size, e.g. `std::vector<int> out;`."""
    return set(re.findall(r"std::vector<[^;()]*>\s+(\w+)\s*(?:;|\{\s*\})", text))


def detect(code):
    """Return candidate findings [{"pattern_id", "line", "evidence"}] from fixed rules, one per pattern and line."""
    lines = code.splitlines()
    codes = strip_non_code(code).split("\n")[:len(lines)]  # same line numbers as lines; comments and strings gone
    codes += [""] * (len(lines) - len(codes))
    text = "\n".join(codes)
    in_loop = loop_lines(codes)
    found = []

    def add(pid, n):
        """Record a candidate finding for pattern pid on 1-based line n (quoting that line)."""
        if not any(f["pattern_id"] == pid and f["line"] == n for f in found):
            found.append({"pattern_id": pid, "line": n, "evidence": lines[n - 1].strip()})

    reserved = set(re.findall(r"(\w+)\s*\.\s*reserve\s*\(", text))
    constants = set(re.findall(r"\bconstexpr\s+[\w:]+\s+(\w+)\s*=", text)) | \
        set(re.findall(r"\bconst\s+[\w:]+\s+(\w+)\s*=\s*\d+\s*;", text))  # divisors the compiler knows
    in_run = run_lines(codes)
    vectors = vector_names(text)
    floats = float_names(text)
    virtuals = set(re.findall(r"\bvirtual\b[^;{(]*?(?<!~)\b(\w+)\s*\(", text))  # not the destructor
    finals = set(re.findall(r"\b(?:struct|class)\s+(\w+)\s+final\b", text))
    for n, c in enumerate(codes, start=1):
        loop = n in in_loop
        # node_container: std::map / std::set / std::list (not the unordered ones)
        if re.search(r"std::(?:map|set|list|multimap|multiset)\s*<", c):
            add("node_container", n)
        if re.search(r"std::function\s*<", c):
            add("std_function_overhead", n)
        m = re.search(r"std::unordered_(?:map|set)\s*<[^;]*>\s+(\w+)", c)
        if m and m.group(1) not in reserved:
            add("hash_map_misuse", n)  # grows and rehashes: no reserve() anywhere
        if re.search(r"\bthrow\b", c) and (loop or n not in in_run):
            add("exceptions_on_hot_path", n)  # in a loop, or in a helper (called per element); not a one-off check
        if re.search(r"std::shared_ptr\s*<[^>]*>\s+\w+\s*[,)]", c):
            add("shared_ptr_copy", n)  # shared_ptr parameter taken by value
        if BY_VALUE.search(c) and not re.search(r"\brun\s*\(", c):
            add("copy_by_value", n)  # vector/string parameter by value, in any position
        m = U32_COUNTER.search(c)
        if m:
            header, body = loop_text(codes, n)
            i = re.escape(m.group(1))
            if re.search(rf"\b{i}\s*<=?\s*[^;]*\.\s*size\s*\(", header) or \
                    re.search(rf"\[[^\]]*(?:\b{i}\s*\*|\*\s*{i}\b)[^\]]*\]", body):
                add("signed_vs_unsigned", n)  # vs a 64-bit size(), or a[i * stride]; `i < n` with unsigned n is fine
        if not loop:
            continue
        m = re.search(r"\b(\w+)\s*\.\s*(?:push_back|emplace_back)\s*\(", c)
        if m and m.group(1) in vectors and m.group(1) not in reserved:
            add("missing_reserve", n)
        if re.search(r"\bnew\s+\w|std::make_(?:shared|unique)\s*<|" + DECL, c):
            add("heap_alloc_in_loop", n)
        divisors = re.findall(r"[%/]=?\s*([A-Za-z_]\w*)\b", c)  # x % n, x / n, x %= n, x /= n
        if any(d not in constants and d not in COMPILE_TIME for d in divisors):
            add("expensive_division", n)  # a variable divisor (not a literal, a constant or sizeof)
        if re.search(r"std::(?:stringstream|istringstream|stoi|stol|stoul|stoull|stod|stof)\b|\b(?:atoi|atof|sscanf)\s*\(", c):
            add("text_parsing", n)
        if re.search(r"std::to_string\s*\(", c):
            add("string_building", n)
        if LOGGING.search(c) and not cold(codes, n, in_loop):
            add("logging_on_hot_path", n)  # output per element; an error path that exits or is marked cold is skipped
        if SYSCALL.search(c) and not cold(codes, n, in_loop):
            add("syscall_on_hot_path", n)  # a clock read, getenv, sleep/yield or file call per element
        if any(re.search(rf"\b{re.escape(f)}\b", c) for f in floats) and \
                any(inexact_in_float(x) for x in DOUBLE_LITERAL.findall(c)):
            add("float_double_mixing", n)  # exact literals (0.5, 2.0) skipped: g++ -O2 keeps `x * 0.5` in float
        for receiver, method in re.findall(r"(\w+)(?:\s*\[[^\]]*\])?\s*->\s*(\w+)\s*\(", c):
            if method in virtuals and not devirtualised(codes, receiver, finals):
                add("compile_time_dispatch", n)  # an indirect call per element through a base pointer
    return found


PATTERNS = {p["id"]: p for p in CATALOG}


def as_findings(candidates):
    """Turn detector candidates into review findings (catalog problem/fix text, marked as from a detector)."""
    return [{**c, "problem": PATTERNS[c["pattern_id"]]["problem"], "fix": PATTERNS[c["pattern_id"]]["fix"],
             "expected_impact": "medium", "source": "detector"} for c in candidates]
