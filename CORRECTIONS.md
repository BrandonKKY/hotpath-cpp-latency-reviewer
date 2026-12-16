# Corrections
| date | what went wrong | layer it should be caught at | check added | file |
|---|---|---|---|---|
| 2026-12-16 | Dropped findings showed as bare bullets under the table (gr.Markdown hides its label), so they read as real findings (reviewer agent) | test | test_ungrounded_finding_is_shown_as_dropped_not_as_a_finding | tests/test_app.py |
| 2026-12-16 | Model text went raw into gr.Markdown: `std::map<double, int*>` lost `<...>` as HTML, `*`/`_` became italics (/code-review) | test | test_md_escape_keeps_cpp_literal, test_model_message_is_escaped_in_summary | tests/test_app.py |
| 2026-12-16 | Demo-load race: I called it "accepted, humans are slower"; a slow browser or double-click hits it (/code-review) | architecture (no server round trip) + test | test_demo_buttons_run_in_browser_only (fails on old wiring) | app.py, tests/test_app.py |
| 2026-12-16 | UI construction untested: a Gradio API break would only show on `python app.py` (reviewer agent) | test | test_ui_builds_with_installed_gradio | tests/test_app.py |
