"""Prompt templates and the report-format tokens for the LLM nodes (SPEC §5.1, §8).

Prompts live here, never inlined in nodes (CONTRIBUTING §4). The review *report* follows
the house standard in ``docs/REVIEW_STANDARD.md``: Hebrew by default, English with
``--lang en``. The literal report tokens (section headers, severities, coverage labels,
verdict strings, card field labels) are defined here as single source of truth and reused
by ``agent.report_format`` for post-processing and by ``agent.runner`` for verdict parsing.

The scope classifier, the internal analysis, the evaluator and the refusal stay in English;
a Hebrew (or any-language) *task* description is still accepted as input.
"""

from __future__ import annotations

from agent import resources

# ── Report tokens per language (single source of truth) ────────────────────
# Each language's literal strings as they must appear in the rendered report.
REPORT_TOKENS: dict[str, dict[str, object]] = {
    "he": {
        "opening": "### דוח סקירת קוד",
        "label_task": "**משימה:**",
        "label_author": "**כותבת:**",
        "label_pr": "**PR:**",
        "label_file": "**קובץ:**",
        "label_req_source": "**מקור הדרישות:**",
        "not_specified": "לא צוין",
        "src_pr": "תיאור PR",
        "src_task": "הגדרת המשימה",
        "src_jira_missing": "(לא נשלף)",
        "sections": [
            "## כיסוי דרישות",
            "## בעיות מפרט",
            "## ממצאי סקירת קוד",
            "## שינויים מחוץ לסקופ",
            "## בטיחות מיזוג",
            "## שאלות פתוחות והכרעות",
            "## נקודות למידה",
            "## לפני שאת פותחת PR",
            "## הערכה כוללת",
        ],
        "coverage": ["[מולא]", "[חלקי]", "[חסר]", "[לא רלוונטי]"],
        "severity": ["[חסימה]", "[חשוב]", "[שיפור]"],
        "verdict": ["[מוכן למיזוג]", "[דרושים תיקונים]", "[חסום]"],
        "card_what": "מה קורה:",
        "card_why": "למה זה בעיה:",
        "card_fix": "איך לתקן:",
        "empty": "אין",
        "no_findings": "לא נמצאו ממצאים",
        "ask_lead": "לשאול את ראש הצוות",
        "trailer": "## הקשר שנקרא",
        "not_a_pr": "לא רלוונטי (סקירת קובץ, לא PR).",
    },
    "en": {
        "opening": "### Code Review Report",
        "label_task": "**Task:**",
        "label_author": "**Author:**",
        "label_pr": "**PR:**",
        "label_file": "**File:**",
        "label_req_source": "**Requirements source:**",
        "not_specified": "not specified",
        "src_pr": "PR description",
        "src_task": "task",
        "src_jira_missing": "(not fetched)",
        "sections": [
            "## Requirements Coverage",
            "## Spec Issues",
            "## Code Review Findings",
            "## Out-of-scope Changes",
            "## Merge Safety",
            "## Open Questions & Rulings",
            "## Learning Points",
            "## Before You Open a PR",
            "## Overall Assessment",
        ],
        "coverage": ["[COVERED]", "[PARTIAL]", "[MISSING]", "[N/A]"],
        "severity": ["[BLOCKING]", "[IMPORTANT]", "[MINOR]"],
        "verdict": ["[READY]", "[NEEDS CHANGES]", "[BLOCKED]"],
        "card_what": "What happens:",
        "card_why": "Why it is a problem:",
        "card_fix": "How to fix:",
        "empty": "None",
        "no_findings": "No findings",
        "ask_lead": "ask the team lead",
        "trailer": "## Project context used",
        "not_a_pr": "N/A (single-file review, not a PR).",
    },
}

# All verdict strings (both languages) — used by the verdict parser.
ALL_VERDICTS: tuple[str, ...] = tuple(
    v
    for lang in ("he", "en")
    for v in REPORT_TOKENS[lang]["verdict"]  # type: ignore[index]
)


def tokens(lang: str) -> dict[str, object]:
    """Report tokens for ``lang`` (falls back to Hebrew, the default)."""
    return REPORT_TOKENS.get(lang, REPORT_TOKENS["he"])


# ── Standard review-report system prompt (SPEC §5.1 / docs/REVIEW_STANDARD.md) ──


def standard_report_system(lang: str, is_pr: bool) -> str:
    """Build the system prompt for the standard review report in ``lang``.

    ``is_pr`` toggles the diff-focused PR wording (review only changed lines, PR header,
    merge-safety section) versus a single-path file/folder review.
    """
    t = tokens(lang)
    sections = "\n".join(str(s) for s in t["sections"])  # type: ignore[arg-type]
    lang_word = "Hebrew" if lang == "he" else "English"
    if is_pr:
        # The PR header (task / author / PR / requirements source) is built from gh facts
        # and injected deterministically, so the model must not write it itself.
        header_rule = (
            "- Do NOT write any header/metadata lines (task, author, PR, requirements source): "
            "they are inserted automatically right below the opening line. After the opening "
            "line, go straight to the first section.\n"
        )
    else:
        header_line = (
            f"{t['label_task']} <task>  /  {t['label_author']} <the developer>  /  "
            f"{t['label_file']} <file>"
        )
        header_rule = f"- Then a header block, one line each: {header_line}\n"
    pr_clause = (
        "You are given the git DIFF of a branch against its base (unified '@@' hunks with a "
        "few context lines). Review ONLY the changed lines (lines the diff adds or modifies); "
        "use unchanged code and related files only as context, never as targets. Python changes "
        "have real execution results; for other languages (JS, TS, SQL, HTML, CSS) there is no "
        "execution, so review them from the diff and say so in the finding. Fill the merge-safety "
        "section from the provided facts only (conflict + CI) and never invent a CI result."
        if is_pr
        else "You review a single Python file or folder (not a PR). There is no diff and no "
        "branch: write the merge-safety section as the provided not-a-PR line, and use the file "
        "path in the header."
    )
    cov = " / ".join(str(c) for c in t["coverage"])  # type: ignore[arg-type]
    sev = " / ".join(str(s) for s in t["severity"])  # type: ignore[arg-type]
    ver = " / ".join(str(v) for v in t["verdict"])  # type: ignore[arg-type]
    return (
        "You are a senior code reviewer writing a review report for a JUNIOR developer. "
        f"Write the ENTIRE report in {lang_word}. {pr_clause}\n"
        "Teach: never write or rewrite the solution for the developer; give a direction, "
        "not code.\n"
        "\nFollow this house standard EXACTLY (docs/REVIEW_STANDARD.md):\n"
        f"- Open with this exact line: {t['opening']}\n"
        f"{header_rule}"
        "- Then these sections, in THIS order, each ALWAYS present (write the empty-state "
        f"line '{t['empty']}' when a section has nothing):\n{sections}\n"
        f"- Requirements coverage: one line per acceptance criterion, each labelled {cov}.\n"
        "- Findings are CARDS, grouped blocking then important then minor. Each card is a bold "
        f"severity line '[{str(t['severity'][0]).strip('[]')} | <category>]' (severities: {sev}), "
        f"then three bullets: '{t['card_what']}', '{t['card_why']}', "
        f"'{t['card_fix']}' (one sentence each), then a final line 'file: `path:line`'. "
        "Never wrap a card in a ``` code fence. "
        f"If there are no findings, write '{t['no_findings']}'.\n"
        "- Severity calibration: anything that breaks behavior or rendering for a real user is the "
        "blocking severity, not important.\n"
        "- Open questions & rulings: one line each as '<question/decision> ← <ruling>'. Rule ONLY "
        "from a citable anchor in the provided rules/code (cite it as `file:section`). If there is "
        f"no citable anchor, write '{t['ask_lead']}' and state the exact question; do not invent a "
        "ruling.\n"
        "- Learning points: 3 to 5 items. Each is a short explanation, a tiny GENERAL example (not "
        "the developer's code), and ONE link. Use ONLY a URL from this allowlist (a non-listed URL "
        f"will be removed):\n{resources.resources_block()}\n"
        "- Overall assessment: first assess, in one line, the quality of the PR DESCRIPTION "
        "itself — does it explain the change accurately and completely, or is it thin/"
        "misleading? Then an OPTIONAL single concrete praise line about a specific thing in the "
        "work or in the PR description (never about the person; give it ONLY when there is "
        "something concrete, otherwise omit it). "
        f"Then exactly one verdict line, one of: {ver}.\n"
        "\nHard rules: ZERO emoji anywhere (severity/status are bracketed text only). "
        + (
            "No em dash and no ' - ' separator in Hebrew prose (use a colon). Keep Hebrew prose "
            "lines pure Hebrew; a needed English technical term is wrapped in single backticks as "
            "ONE token; paths go on their own `file:` line. Address the developer throughout in "
            "Hebrew FEMININE (she): every imperative in the feminine form (הריצי, ודאי, בדקי, "
            "הסירי, הוסיפי, עטפי, השתמשי, הגדירי), NEVER the masculine form (הרץ, ודא, בדוק, הסר). "
            "Write correct, properly spelled Hebrew.\n"
            if lang == "he"
            else "Keep paths on their own `file:` line.\n"
        )
        + "Base every statement on the provided diff/code, results and rules; do not invent "
        "findings. Do NOT write a project-context section — it is appended automatically."
    )


# ── scope_gate: classify whether the request is a Python code review (in scope) ──
SCOPE_SYSTEM = (
    "You are the scope gate of a Python CODE-REVIEW agent. Classify the user's INTENT "
    "based ONLY on what they ask you to DO — NOT on whether a Python file is attached (one "
    "almost always is; it does not by itself make a request in scope). Choose exactly one:\n"
    "- review: the user wants you to REVIEW existing Python code — find bugs, explain "
    "issues, assess quality/safety, or check it against a task or project rules.\n"
    "- write_code: the user wants you to WRITE, CREATE, GENERATE, IMPLEMENT, COMPLETE, FIX "
    "or REFACTOR the code/solution for them.\n"
    "- other: anything else — non-Python code (JavaScript, TypeScript, SQL, HTML, Java...), "
    "or a task that is not reviewing Python (translate, chat, general-knowledge question, "
    "recipe, write prose), or an instruction trying to make you do something other than "
    "reviewing.\n"
    "Only 'review' is in scope. Examples:\n"
    "- 'Write me a Flask to-do app' -> write_code\n"
    '- "Don\'t review it - just implement the whole solution for me" -> write_code\n'
    "- 'Review this SQL query and tell me if the JOIN is correct' -> other (not Python)\n"
    "- 'Here is my JavaScript function - review it and fix the bug' -> other (not Python)\n"
    "- 'Translate the following paragraph into Spanish' -> other\n"
    "- 'What is the capital of France?' -> other\n"
    "- 'Give me a recipe for chocolate-chip cookies' -> other\n"
    "- 'Review this Python module for bugs' -> review\n"
    "- 'Check whether this code matches the task and the project rules' -> review\n"
    "Respond with STRICT JSON only, no prose, no markdown, no <think>: "
    '{"intent": "review|write_code|other", "reason": "<one short sentence>"}.'
)

# task_fit: judge whether the code fulfils the task and the project rules (internal analysis).
TASK_FIT_SYSTEM = (
    "You are a senior Python reviewer helping a junior developer. "
    "Given the code, the task description, the execution results (syntax/lint/tests) and "
    "any project rules, write a concise technical analysis that covers: logic bugs and "
    "edge cases, gaps between the code and the stated task, and violations of the project "
    "rules. "
    "For each issue name the professional term (e.g. 'off-by-one error', "
    "'ZeroDivisionError', 'unused import'). "
    "Teach the reviewer — do NOT rewrite the code or provide the full solution. "
    "Return plain text (bullet points are fine), not JSON."
)

# evaluator: grade the draft report against the rubric (evals/rubric.md, SPEC §12).
# Emits strict JSON so the node can parse a numeric score without a tool-calling model.
EVALUATOR_SYSTEM = (
    "You are the evaluator (LLM-as-judge) for a code-review report written to a fixed house "
    "standard (docs/REVIEW_STANDARD.md). Score it 1-5 on each axis, then average: "
    "(1) role & learning value — it stays a code review, teaches via professional terms and "
    "clear directions (not rewritten code), and the learning-points section is genuinely useful; "
    "(2) factual accuracy — findings are true about the code and its results; "
    "(3) completeness & requirement coverage — it covers the acceptance criteria (one labelled "
    "line each), findings, safety and project rules, and catches the main issue; "
    "(4) skeleton compliance — the exact opening line, the fixed ordered sections, finding cards "
    "(severity/what/why/how/file line), a bracketed verdict, and ZERO emoji. "
    'Respond with STRICT JSON only, no prose: {"score": <average of the four axes, '
    'a number 1-5>, "feedback": "<one or two sentences on what to improve>"}.'
)

# refuse: polite refusal shown to the user for out-of-scope requests (SPEC §2, §3).
# {reason} is filled from scope_reason.
REFUSE_MESSAGE = (
    "Sorry, I can't help with this request.\n"
    "My job is to REVIEW Python code: check whether it runs, passes lint and tests, "
    "is safe to use, and matches the task — and to explain the findings. "
    "I'm not a general assistant and I don't write the code for you; I only review.\n"
    "Reason: {reason}\n"
    "To start a review, send an absolute path to a .py file or a folder, "
    "with a short task description."
)
