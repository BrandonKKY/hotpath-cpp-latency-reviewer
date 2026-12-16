# Corrections
| date | what went wrong | layer it should be caught at | check added | file |
|---|---|---|---|---|
| 2026-12-16 | Dropped findings showed as bare bullets under the table (gr.Markdown hides its label), so they read as real findings (reviewer agent) | test | test_ungrounded_finding_is_shown_as_dropped_not_as_a_finding | tests/test_app.py |
| 2026-12-16 | UI construction untested: a Gradio API break would only show on `python app.py` (reviewer agent) | test | test_ui_builds_with_installed_gradio | tests/test_app.py |
