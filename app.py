"""Gradio UI: paste C++, click Review, see findings, a rewrite and whether both compile. Logic lives in reviewer.py and verify.py."""

import html
import json
import os
import re
import time

from providers import ProviderError, ollama_ask
from reviewer import review_code
from verify import CXX_FLAGS, compile_code

EXAMPLES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples")
TABLE_HEADERS = ["Line", "Impact", "Pattern", "Evidence", "Problem", "Fix"]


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


def run_review(code, ask_fn=ollama_ask):
    """Review the code and return (summary, table rows, dropped findings, rewrite, info) for the UI."""
    start = time.perf_counter()
    try:
        out = review_code(code, ask_fn=ask_fn)
    except ProviderError as e:
        return f"**Error:** {e}", [], "", "", ""
    except Exception as e:  # last resort so the page never shows a traceback
        return f"**Unexpected error:** {type(e).__name__}: {e}", [], "", "", ""
    seconds = time.perf_counter() - start

    review = out["review"]
    rows = [[f["line"], f["expected_impact"], f["pattern_id"], f["evidence"], f["problem"], f["fix"]]
            for f in review["findings"]]
    summary = f"**Status:** {review['status']}, {len(rows)} finding(s). {md_escape(review['message'])}"
    dropped = "\n".join(f"- line {f['line']} `{f['pattern_id']}`: evidence \"{md_escape(f['evidence'])}\" "
                        "isn't on that line" for f in out["dropped"])
    if dropped:  # Markdown hides its label, so say in the text that these failed the grounding check
        dropped = "**Dropped (quoted evidence not found on the cited line):**\n" + dropped
    info = (f"{out['model']}, {seconds:.1f} s, {out['attempts']} attempt(s), "
            f"{out['tokens_in']} in / {out['tokens_out']} out tokens")
    return summary, rows, dropped, review["rewritten_code"], info


def compile_report(code, rewrite, compile_fn=compile_code):
    """Compile the original and the rewrite and return (status line, g++ output) for the page."""
    parts, outputs = [], []
    for label, source in (("Original", code), ("Rewrite", rewrite)):
        if not source or not source.strip():
            parts.append(f"{label}: nothing to compile")
            continue
        result = compile_fn(source)
        parts.append(f"{label}: {'compiles' if result['ok'] else '**does NOT compile**'} ({result['seconds']:.1f} s)")
        if result["errors"]:
            outputs.append(f"// {label}\n{result['errors']}")
    return f"**g++ {' '.join(CXX_FLAGS)}:** " + " · ".join(parts), "\n\n".join(outputs)


def build_ui():
    """Lay out the page: code box and buttons on the left, the review on the right."""
    import gradio as gr  # imported here so the tests above don't need to load Gradio

    with gr.Blocks(title="HotPath C++ latency reviewer") as demo:
        gr.Markdown("# HotPath\nPaste a C++ function `uint64_t run(const std::vector<uint64_t>& input)` "
                    "and click **Review** to find hot-path latency problems.")
        with gr.Row():
            with gr.Column():
                code = gr.Code(language="cpp", label="Your C++ code", lines=22)
                with gr.Row():
                    demo_map = gr.Button("Demo: map order book")
                    demo_parse = gr.Button("Demo: stringstream parser")
                    demo_broken = gr.Button("Demo: broken code")
                review_btn = gr.Button("Review", variant="primary")
            with gr.Column():
                summary = gr.Markdown()
                table = gr.Dataframe(headers=TABLE_HEADERS, label="Findings", wrap=True)
                dropped = gr.Markdown(label="Dropped findings")
                rewrite = gr.Code(language="cpp", label="Rewritten code")
                compile_status = gr.Markdown()
                compile_output = gr.Code(label="g++ output", lines=8)  # plain text: no Markdown or HTML parsing
                info = gr.Markdown()

        # Demo text is set in the browser (js, no server round trip), so a Review click right after
        # can't send the old empty box: a server-side load left a gap of a few ms where it could.
        demo_map.click(None, outputs=code, js=f"() => {json.dumps(load_example('map_orderbook.cpp'))}")
        demo_parse.click(None, outputs=code, js=f"() => {json.dumps(load_example('stringstream_parser.cpp'))}")
        demo_broken.click(None, outputs=code, js=f"() => {json.dumps(load_example('broken.cpp'))}")
        # .then (not .success): the original is compiled even when the model call failed
        review_btn.click(run_review, inputs=code, outputs=[summary, table, dropped, rewrite, info]).then(
            compile_report, inputs=[code, rewrite], outputs=[compile_status, compile_output])
    return demo


if __name__ == "__main__":
    build_ui().launch(server_name="127.0.0.1", server_port=7860)  # localhost only, not the network
