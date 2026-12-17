"""Gradio UI: paste C++, click Review, see findings, a rewrite, and whether the rewrite is right and faster. Logic lives in reviewer.py and verify.py."""

import html
import json
import os
import re
import time

from agent import ASK_FN, MAX_FIXES, REPLAY_DIR, TAPE_DIR, TAPE_MODE, optimize
from providers import ProviderError
from reviewer import review_code
from runlog import optimize_events, write_trace
from verify import CXX_FLAGS, TIME_N, check

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples")
TABLE_HEADERS = ["Line", "Impact", "Pattern", "Evidence", "Problem", "Fix"]
BENCH_HEADERS = ["Version", "Result", f"Output on n={TIME_N}", "Best median (ms)", "Speed-up"]
IMPACT_ORDER = ["low", "medium", "high"]
STATUS_WORDS = {"ran": "ran", "no_code": "nothing to run", "compile_error": "does NOT compile",
                "refused": "refused (forbidden call)", "link_error": "link error", "crashed": "crashed",
                "timeout": "timed out", "tampered": "output tampered", "built": "built, not run"}


def md_escape(text):
    """Make model text show literally in Markdown, so std::map<int*> isn't eaten as HTML or turned into italics."""
    text = html.escape(str(text), quote=False)  # < > & become entities: no HTML tags
    return re.sub(r"([\\`*_\[\]#|~])", r"\\\1", text)  # backslash the Markdown formatting characters


def load_example(name):
    """Return the text of a demo snippet from examples/, or a comment saying it couldn't be read."""
    try:
        with open(os.path.join(EXAMPLES_DIR, name), encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        return f"// Couldn't load {name}: {e}"


def run_review(code, ask_fn=ASK_FN):
    """Review the code and return (summary, table rows, dropped findings, rewrite, info) for the UI."""
    start = time.perf_counter()
    try:
        out = review_code(code, ask_fn=ask_fn)
    except ProviderError as e:
        return f"**Error:** {e}", [], "", "", ""
    except Exception as e:  # last resort so the page never shows a traceback
        return f"**Unexpected error:** {type(e).__name__}: {e}", [], "", "", ""
    return format_review(out, time.perf_counter() - start)


def format_review(out, seconds):
    """Turn review_code's result into (summary, table rows, dropped findings, rewrite, info) for the UI."""
    review = out["review"]
    rows = [[f["line"], f["expected_impact"], f["pattern_id"] + (" (rule)" if f.get("source") == "detector" else ""),
             f["evidence"], f["problem"], f["fix"]] for f in review["findings"]]  # "(rule)": a fixed check, not the model
    summary = f"**Status:** {review['status']}, {len(rows)} finding(s). {md_escape(review['message'])}"
    dropped = "\n".join(f"- line {f['line']} `{f['pattern_id']}`: evidence \"{md_escape(f['evidence'])}\": "
                        f"{md_escape(f['dropped_because'])}" for f in out["dropped"])
    if dropped:  # Markdown hides its label, so say in the text why these were dropped
        dropped = "**Dropped (failed the evidence or keyword check):**\n" + dropped
    info = (f"{out['model']}, {seconds:.1f} s, {out['attempts']} attempt(s), "
            f"{out['tokens_in']} in / {out['tokens_out']} out tokens")
    if out["includes_added"]:
        info += f"; put back {len(out['includes_added'])} #include line(s) the rewrite dropped"
    return summary, rows, dropped, review["rewritten_code"], info


def ai_expected(findings):
    """Return 'high impact (3 findings)' from the findings table's Impact column, or '' if there are none."""
    impacts = [row[1] for row in findings or [] if len(row) > 1 and row[1] in IMPACT_ORDER]
    if not impacts:
        return ""
    return f"{max(impacts, key=IMPACT_ORDER.index)} impact ({len(impacts)} finding{'s' if len(impacts) != 1 else ''})"


def measured(result):
    """Describe the measured speed-up in words, honest about noise (no claim unless the runs separate)."""
    s = result["speedup"]
    if not s:
        return ""
    if result["within_noise"]:
        return f"no measurable difference ({s:.2f}x, within noise)"
    return f"{s:.1f}x faster" if s > 1 else f"{1 / s:.1f}x slower"


def verify_report(code, rewrite, findings=None, check_fn=check):
    """Build, run, compare and time both versions; return (verdict line, results rows, g++/run output) for the page."""
    return format_check(check_fn(code, rewrite), findings)


def format_check(r, findings=None):
    """Turn check()'s result into (verdict line, results rows, g++/run output) for the page."""
    rows, outputs = [], []
    for key, label in (("original", "Original"), ("rewrite", "Rewrite")):
        v = r[key]
        last_output = v["cases"][-1][1] if v.get("cases") else ""
        timed = r["verdict"] == "PASS" and v.get("times")  # a wrong answer's time means nothing: don't show one
        best = f"{min(v['times']) / 1e6:.3f}" if timed else ""
        rows.append([label, STATUS_WORDS.get(v["status"], v["status"]), last_output, best, ""])
        if v["errors"] and v["status"] != "no_code":
            outputs.append(f"// {label}\n{v['errors']}")
    if r["speedup"]:
        rows[1][4] = f"{r['speedup']:.2f}x"
    parts = [f"**AI expected:** {ai_expected(findings)}"] if ai_expected(findings) else []
    if measured(r):
        parts.append(f"**measured:** {measured(r)}")
    message = md_escape(r["message"])  # check() messages can hold C++ like <x> or *p
    if r["verdict"]:
        message = message.replace(r["verdict"], f"**{r['verdict']}**", 1)
    parts.append(message)
    return " · ".join(parts) + f" ({r['seconds']:.1f} s, g++ {' '.join(CXX_FLAGS)})", rows, "\n\n".join(outputs)


def format_rounds(r):
    """Describe the optimize decision and each checked rewrite as a Markdown list."""
    lines = [f"**Optimize: {r['decision']}.** {md_escape(r['reason'])}"]
    if r.get("samples"):  # extra rewrites best_of built and timed before round 1
        lines.append(f"Also checked {len(r['samples'])} sampled rewrite(s): "
                     + "; ".join(md_escape(x["check"]["message"]) for x in r["samples"]))
    for n, rnd in enumerate(r["rounds"], start=1):
        lines.append(f"{n}. {md_escape(rnd['note'])}: {md_escape(rnd['failure'] or rnd['check']['message'])}")
    return "\n".join(lines)


def shown_path(path):
    """Return path relative to the current folder, or as given if it is on another drive (relpath raises there)."""
    try:
        return os.path.relpath(path)
    except ValueError:
        return path


def run_optimize(code, ask_fn=ASK_FN, check_fn=check):
    """Run the optimize loop; return the review outputs, the round log and the last check's outputs for the page."""
    try:
        r = optimize(code, ask_fn=ask_fn, check_fn=check_fn)
    except Exception as e:  # last resort so the page never shows a traceback
        return f"**Unexpected error:** {type(e).__name__}: {e}", [], "", "", "", "", "", [], ""
    try:
        trace_path = write_trace(optimize_events(code, r, REPLAY_DIR))  # every run is saved, failed ones too
    except Exception:  # the trace runs g++, git and Ollama for its versions pin; never let it lose the result
        trace_path = ""
    if r["rounds"]:  # show the last rewrite that was checked: the accepted one, or the last that failed
        last = r["rounds"][-1]["check"]
    else:  # no rewrite was checked (model down or no rewrite): still build and run the original, like Review
        last = check_fn(code, "")
    if r["review"] is None:  # the model call failed: the reason, plus the original's compile result
        return (f"**Error:** {md_escape(r['reason'])}", [], "", "", "", format_rounds(r)) + format_check(last)
    summary, rows, dropped, rewrite, _ = format_review(r["review"], r["seconds"])
    if r["rounds"]:
        rewrite = r["rounds"][-1]["rewrite"]
    verdict, bench, run_out = format_check(last, rows)
    info = (f"{r['review']['model']}, {r['seconds']:.1f} s in all, {len(r['rounds'])} rewrite(s) checked, "
            f"{r['tokens_in']} in / {r['tokens_out']} out tokens")
    if r["review"]["includes_added"]:
        info += f"; put back {len(r['review']['includes_added'])} #include line(s) the review's rewrite dropped"
    if trace_path:
        info += f"; trace: `{shown_path(trace_path)}`"
    return summary, rows, dropped, rewrite, info, format_rounds(r), verdict, bench, run_out


def build_ui():
    """Lay out the page: code box and buttons on the left, the review on the right."""
    import gradio as gr  # imported here so the tests above don't need to load Gradio

    with gr.Blocks(title="HotPath C++ latency reviewer") as demo:
        gr.Markdown("# HotPath\nPaste a C++ function `uint64_t run(const std::vector<uint64_t>& input)` "
                    "and click **Review** to find hot-path latency problems, or **Optimize** to also send a failing "
                    "rewrite back to the model.")
        with gr.Row():
            with gr.Column():
                code = gr.Code(language="cpp", label="Your C++ code", lines=22)
                with gr.Row():
                    demo_map = gr.Button("Demo: map order book")
                    demo_parse = gr.Button("Demo: stringstream parser")
                    demo_broken = gr.Button("Demo: broken code")
                review_btn = gr.Button("Review", variant="primary")
                optimize_btn = gr.Button(f"Optimize: review, then fix a failing rewrite (up to {MAX_FIXES} tries)")
            with gr.Column():
                summary = gr.Markdown()
                table = gr.Dataframe(headers=TABLE_HEADERS, label="Findings", wrap=True, type="array")
                dropped = gr.Markdown(label="Dropped findings")
                rewrite = gr.Code(language="cpp", label="Rewritten code")
                verdict = gr.Markdown()
                bench_table = gr.Dataframe(headers=BENCH_HEADERS, label="Run on the same inputs", wrap=True)
                run_output = gr.Code(label="g++ / run output", lines=8)  # plain text: no Markdown or HTML parsing
                info = gr.Markdown()
                rounds = gr.Markdown()  # the optimize loop's decision and one line per checked rewrite

        # Demo text is set in the browser (js, no server round trip), so a Review click right after
        # can't send the old empty box: a server-side load left a gap of a few ms where it could.
        demo_map.click(None, outputs=code, js=f"() => {json.dumps(load_example('map_orderbook.cpp'))}")
        demo_parse.click(None, outputs=code, js=f"() => {json.dumps(load_example('stringstream_parser.cpp'))}")
        demo_broken.click(None, outputs=code, js=f"() => {json.dumps(load_example('broken.cpp'))}")
        # .then (not .success): the original is still built and run when the model call failed
        review_btn.click(run_review, inputs=code, outputs=[summary, table, dropped, rewrite, info]).then(
            verify_report, inputs=[code, rewrite, table], outputs=[verdict, bench_table, run_output])
        review_btn.click(None, outputs=rounds, js="() => ''")  # a plain review has no optimize log (browser only)
        optimize_btn.click(run_optimize, inputs=code, outputs=[summary, table, dropped, rewrite, info, rounds,
                                                               verdict, bench_table, run_output])
    return demo


if __name__ == "__main__":
    if TAPE_MODE:
        print(f"{TAPE_MODE}: model answers {'from' if TAPE_MODE == 'replay' else 'saved to'} {TAPE_DIR}")
    build_ui().launch(server_name="127.0.0.1", server_port=7860)  # localhost only, not the network
