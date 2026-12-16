# HotPath: instructions for Claude Code

1. **Read `context/CAPSTONE_BRIEF.md` first**, then `context/README.md`. They are the source of truth for requirements, decisions and what's left.
2. **Claude writes the code, Brandon approves (changed 16 Dec 2026 at his request).** No TODO(human) hand-offs. Work "sharpened": start from raw evidence (real g++/model output on this machine), prototype any choice an experiment can settle and recommend from what you saw, leave preference/policy choices to Brandon. Keep the code simple enough that he can explain every line in the Q&A, explain each piece briefly, one step per commit.
3. Follow the tiered build order in `context/HotPath_Build_Plan.md`. Tier 1 must work end to end before anything else.
4. Hard rules from the course requirements:
   - `SYSTEM_PROMPT` is a named constant at the top of `prompts.py`.
   - One-sentence comment on every function.
   - Every API and compile call is wrapped in error handling with a clear user message; the app never crashes.
   - API keys come only from `.env` (python-dotenv). Never print or commit them. `.env` must be in `.gitignore` before the first commit.
   - Python 3.10+; dependencies in `requirements.txt`.
5. LLM: Ollama is primary (`OLLAMA_HOST` / `OLLAMA_MODEL` from `.env`, default `qwen2.5-coder:7b`); Gemini (`GEMINI_API_KEY`) is an optional fallback. The Claude API is not used. This overrides the Claude-primary decision in `context/CAPSTONE_BRIEF.md`.
6. C++ snippets use the fixed signature `uint64_t run(const std::vector<uint64_t>& input);` compile with `g++ -O2 -std=c++20 -pthread` (MinGW g++ 16.2 on Windows).
7. Environment: Windows 11, PowerShell 5.1 (`curl.exe`, `$env:VAR`). Suggest small commits after each step.
8. Don't commit `context/reference/` (course material).
