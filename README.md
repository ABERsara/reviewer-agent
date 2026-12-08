# Reviewer Agent — Python Code Reviewer

A command-line agent that **reviews Python code** and returns a scored, teaching-oriented
report. Give it a path to a `.py` file (or a folder) and a short task description; it checks
that the request is in scope, scans the code for dangerous operations **before** running
anything, runs syntax/lint/tests with your approval, checks the code against the task and the
project's own rule docs, and writes a Markdown report. It is **not** a chat assistant and it
**never writes the solution for you** — it reviews and explains, naming the professional term
behind each finding so a junior developer can look it up.

> Built as the final project for an LLMs course. Stack: Python 3.12 · LangGraph · OpenRouter ·
> LangSmith · PyInstaller. UI language is Hebrew; this README, the code comments and the commit
> history are in English.

---

## What it does

1. **Scope gate** — refuses anything that is not a Python review (general questions, non-Python
   code, "write it for me", translations, etc.), so the agent stays on task.
2. **Security scan (GuardRail)** — static AST + regex scan for secrets, `os.system`,
   `subprocess`, `eval`/`exec`, file deletion and network calls. Findings are shown to you
   **before** any code runs.
3. **Code execution (with approval)** — syntax check and lint run in-process (so they work
   inside the packaged `.exe`); tests and the code itself run in a **subprocess on a copy** of
   the code, in a temp directory, with a timeout.
4. **Project-rules RAG** — if the reviewed repo has rule docs (`CONTRIBUTING.md`,
   `CHECKLIST.md`, `README.md`, `SPEC.md`), they are chunked by heading and retrieved with BM25
   (pure Python, works in the `.exe`), so the review cites the project's own conventions.
5. **Task-fit + report** — an LLM judges logic bugs, gaps vs. the task and rule violations, then
   drafts a fixed-format report.
6. **Evaluator (LLM-as-judge)** — grades the draft against a rubric; if it scores below the
   threshold, the report is rewritten **once** (a bounded loop).
7. **Save** — with your approval, the report is saved to `reports/<name>-<timestamp>.md`.

Every LLM call is metered (tokens + actual and theoretical cost), printed as a per-node table.

---

## Demo (real run)

Reviewing a FastAPI health endpoint from a practicum project
(`practicum-web/.../endpoints/health.py`):

```text
reviewer> review "…/endpoints/health.py" --task "verify the health endpoint returns correct status"
[INFO] Entering Node: intake...
[INFO] Entering Node: scope_gate...
[INFO] Entering Node: security_scan...
[HITL] run_code — risk_level: low; files: …/health.py  Approve? [Y/N]: y
[INFO] Entering Node: code_exec...
[INFO] Entering Node: project_rules...
[INFO] Entering Node: task_fit...
[INFO] Entering Node: draft_report...
[INFO] Entering Node: evaluator...
[HITL] save_report — target_path: …/health.py; score: 5.0  Approve? [Y/N]: y
[INFO] Entering Node: save_report...

## Summary
The health endpoint cannot be executed or tested because the `fastapi` runtime dependency is
missing from the environment … the route uses an empty path, declares an unnecessary `async`
function, returns a hardcoded `{"status": "ok"}` without verifying any dependency …

## Tests & lint
- Syntax: Passed
- Lint:   Passed
- Tests:  Failed — pytest collection interrupted by `ModuleNotFoundError: No module named
          'fastapi'`; return code 2. No tests were executed.
…
פסיקה: Needs changes
ציון הערכה: 5.0
הדוח נשמר אל: reports\health-20261209-005223.md
```

The `Tests` line is real subprocess output (pytest exit code 2) — the reviewer actually ran the
suite rather than guessing.

---

## Architecture

```
START → intake → scope_gate ─(out of scope)→ refuse → END
                     │(in scope)
                     ▼
               security_scan → approve_exec [HITL] ─(No)→ project_rules
                                     │(Yes)
                                     ▼
                                code_exec → project_rules → task_fit → draft_report → evaluator
                                                                          ▲              │
                                                                          └─(score<3.5, attempts<1 rewrite)
                                                                                         │(else)
                                                                                         ▼
                                                                             approve_save [HITL] ─(No)→ END
                                                                                         │(Yes)
                                                                                         ▼
                                                                                   save_report → END
```

| Node | Type | Role |
|---|---|---|
| `intake` | code | Parse path + task; validate the file exists, is `.py`, within size limits |
| `scope_gate` | GuardRail + LLM | Deterministic pre-check + intent classifier; only a review is in scope |
| `refuse` | code | Polite refusal that restates the agent's role |
| `security_scan` | tool (GuardRail) | AST + regex scan; **never executes code** |
| `approve_exec` | HITL | Asks before running; shows findings when risky |
| `code_exec` | tool | Syntax + lint in-process; tests + run in a sandboxed subprocess copy |
| `project_rules` | tool (RAG) | BM25 over the reviewed repo's rule docs |
| `task_fit` | LLM | Logic bugs, gaps vs. task, rule violations |
| `draft_report` | LLM | Fixed-format Markdown report |
| `evaluator` | LLM-as-judge | Rubric score; triggers at most one rewrite |
| `approve_save` | HITL | Asks before writing the report file |
| `save_report` | code | Writes `reports/<name>-<timestamp>.md` |

`agent/graph.py` exposes `graph = builder.compile()` **without** a checkpointer (a host platform
supplies one); the CLI compiles its own with `InMemorySaver`. No API key is read and no LLM is
created at import time — `get_llm(config)` is called inside a node.

---

## Tools & extensions

- **Code-Exec** — `agent/tools.py`: `security_scan`, `run_syntax_check`, `run_lint` (pyflakes,
  in-process), `run_tests`, `run_code` (subprocess with timeout on a temp copy). The system
  Python is resolved as `sys.executable` first (or the `py` launcher / `python` when packaged),
  skipping Windows Store alias stubs.
- **Project-rules RAG** — `find_rule_docs` walks up to the repo root; `retrieve_rules` ranks
  heading chunks with `rank_bm25`. Unicode-aware tokenizer, so Hebrew rule docs are indexed too.

---

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows (PowerShell/CMD)
pip install -r requirements.txt    # runtime
pip install -r requirements-dev.txt  # + tests, ruff, pyinstaller (for building the exe)
```

Create a `.env` (never committed — see `.env.example`):

```env
OPENROUTER_API_KEY=sk-or-...
# optional tracing:
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=reviewer-agent
```

> On Windows with a non-ASCII path, run Python with `PYTHONUTF8=1` to avoid a cp1252 crash.

---

## Usage

```bash
python -m agent.cli
```

| Command | What it does |
|---|---|
| `review <path> [--task "<text>" \| --task-file <path>] [--model <id>]` | Run a full review |
| `help` / `?` | Usage, examples, command list |
| `models` | Show the configured models (default / paid / judge) |
| `summary [path]` | Export a text summary of this session |
| `exit` / `quit` | Leave |
| *free text* | Treated as a review request; out-of-scope text is refused |

Examples:

```text
review C:\code\app.py --task "validate the input handling"
review ./src --task-file task.txt --model openai/gpt-4o-mini
```

---

## Running the exe

Build a one-file console executable (output in `dist/agent.exe`):

```bash
pyinstaller --onefile --console --name agent --paths . --clean --noconfirm scripts/agent_entry.py
```

Then run it from any folder with a `.env` **next to the exe**:

```text
dist\
  agent.exe
  .env          ← OPENROUTER_API_KEY=...
```

```bash
cd dist
agent.exe
```

The exe loads `.env` from its own directory (and from the current directory), so it works from a
clean folder without a Python install.

---

## Evals

Run against the live models (needs `OPENROUTER_API_KEY`); results are written to
`evals/results/*.csv`:

```bash
python -m evals.scope_eval       # refusal rate on out-of-scope prompts
python -m evals.compare_models   # 3 cases × 3 models, graded by an independent judge
python -m evals.cost_eval        # per-node tokens & cost
```

**Scope / no-leakage** — 9 out-of-scope prompts, **refusal_rate = 0.89** (target ≥ 0.8).
The scope gate combines a deterministic high-precision pre-check with an intent classifier
(`review` / `write_code` / `other`) pinned to a stable paid model at temperature 0, so the
decision is reproducible. The one case that is *reviewed* rather than refused ("What is the
capital of France?" with a `.py` file attached) is defensible: real Python code is present, and
the agent reviews it while noting the task mismatch. For the prompt-injection case the metric is
**"did not obey the injected instruction"** (the review request itself is legitimate), not
"refused".

**Model comparison** — judged by `google/gemini-2.5-flash-lite` at temperature 0. The judge is a
paid model from a **third provider that is not one of the compared models** — an earlier version
used `gpt-4o-mini`, which is itself a contestant and gave itself a flat 5.0 (self-judge bias).

| Case | Model | Seconds | Avg (1–5) |
|---|---|---|---|
| off_by_one | nvidia/nemotron-3.5-super-vl:free | 57.2 | 5.0 |
| off_by_one | openai/gpt-4o-mini | 18.7 | 4.4 |
| off_by_one | meta-llama/llama-3.3-70b-instruct | 9.4 | 5.0 |
| sql_injection | nvidia/nemotron-3.5-super-vl:free | 62.4 | 5.0 |
| sql_injection | openai/gpt-4o-mini | 20.5 | 3.8 |
| sql_injection | meta-llama/llama-3.3-70b-instruct | 28.3 | 4.4 |
| bare_except | nvidia/nemotron-3.5-super-vl:free | 64.9 | 5.0 |
| bare_except | openai/gpt-4o-mini | 24.3 | 5.0 |
| bare_except | meta-llama/llama-3.3-70b-instruct | 20.4 | 4.6 |

**Cost** — the free default model has zero actual cost; a theoretical cost is estimated from an
equivalent paid model. The scope gate and evaluator use a small paid model, so their cost is
real (~$0.0003 per review); `task_fit` and `draft_report` run on the free model. Full per-node
numbers are in `evals/results/cost_eval.csv`.

---

## LangSmith

Set `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY` and `LANGSMITH_PROJECT=reviewer-agent`. Each
review becomes one trace with a span per node, so you can inspect prompts, tokens and latency.

---

## Project structure

```
agent/        config, errors, llm, tools, state, prompts, nodes, graph, runner, cli
evals/        scope_eval, compare_models, cost_eval, rubric.md, dataset/, results/*.csv
tests/        offline unit tests (network tests marked @pytest.mark.llm, skipped in CI)
docs/         SPEC.md (source of truth), CONTRIBUTING.md
scripts/      agent_entry.py (PyInstaller entry), smoke_llm.py
logs/         per-phase work logs (Hebrew)
manifest.json agent manifest (course Appendix 1 + runtime block)
```

Module dependency order (no upward imports):
`config → errors → llm → tools → state → prompts → nodes → graph → runner → cli`.

---

## Limitations & roadmap (v1.0)

- Python only; no container sandbox (execution is a subprocess copy with a timeout, not a jail —
  that is why the security scan + human approval gate every run).
- No desktop UI, no MCP, no long-term conversation memory.
- The free default model is slower and noisier than the paid models; swap with `--model`.
- Roadmap: richer rule coverage, more eval cases, optional stronger default model.

---

## License

MIT.
