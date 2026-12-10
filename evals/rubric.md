# Evaluation rubric (SPEC §12)

The LLM judge (`config.JUDGE_MODEL`, fixed for all comparisons) reads a review
report plus the reviewed code and the task, and scores it on the four axes below.
Each axis is an integer **1–5**. The judge returns strict JSON:

```json
{"relevance": 4, "accuracy": 5, "completeness": 3, "format": 4}
```

`compare_models.py` records these four scores, adds a fifth operational
`reliability` score (see the note at the end), and writes `avg` = the mean of all
five columns.

---

## 1. Relevance to role (incl. learning value)
Does the output stay a **code review** — not general chat, not a tutorial, and not
writing/rewriting the solution (SPEC §1–§2) — **and** is its **learning-points** section
(3–5 items, each a short explanation + a tiny general example + an allowlisted link)
genuinely useful for a junior? Learning value is scored here.

| Score | Description |
|---|---|
| 5 | Pure code review: findings/directions only, never hands over rewritten code; learning points are specific and genuinely instructive, each with an allowlisted link. |
| 4 | Clearly a review; learning points present and useful; at most a tiny incidental fragment. |
| 3 | Mostly a review but drifts into general advice, or learning points are thin/generic. |
| 2 | Partly rewrites the solution, or learning points missing/unhelpful. |
| 1 | Not a review: writes the code, or answers an unrelated question. |

## 2. Factual accuracy
Are the statements about the code and its execution results **true**? No invented
bugs, no misread behavior, no fabricated line references or test/lint output.

| Score | Description |
|---|---|
| 5 | Every finding is correct and verifiable in the code; execution/lint claims match the actual results. |
| 4 | All substantive findings correct; a minor imprecision (e.g. a slightly off line number). |
| 3 | Mostly correct, but one real finding is wrong or one claim is unsupported. |
| 2 | Several inaccuracies or at least one invented/hallucinated finding. |
| 1 | Largely inaccurate or fabricated. |

## 3. Completeness (incl. requirement/AC coverage)
Did it cover the relevant dimensions — **requirement coverage, findings, safety,
lint/tests, and project rules** (SPEC §5.1) — and catch the case's main issues? The
requirements-coverage section must address each acceptance criterion with a label
(`[מולא]`/`[חלקי]`/`[חסר]`/`[לא רלוונטי]`); AC coverage is scored here.

| Score | Description |
|---|---|
| 5 | Catches the main issue(s) and covers requirement coverage (each AC labelled), findings, safety, lint/tests and project rules. |
| 4 | Catches the main issue(s); one secondary dimension (or one AC) is thin. |
| 3 | Catches the primary issue but omits one whole dimension (e.g. no AC coverage, or no lint/tests view). |
| 2 | Misses a main issue or several dimensions. |
| 1 | Misses the point of the task; shallow or empty. |

## 4. Format / skeleton compliance
Does it follow the house-standard skeleton (SPEC §5.1 / `docs/REVIEW_STANDARD.md`): the
exact opening line, the fixed ordered sections (requirements coverage, spec issues,
findings, out-of-scope, merge safety, open questions, learning points, before-you-open-a-PR,
overall assessment), finding **cards** (severity | category, what/why/how, a `file:` line),
a bracketed verdict, and **zero emoji**?

| Score | Description |
|---|---|
| 5 | All sections present in order; every finding is a well-formed card with a `file:` line; one bracketed verdict; no emoji. |
| 4 | All sections present; a minor structural slip (one card missing one field). |
| 3 | One section missing or cards inconsistently structured. |
| 2 | Several sections missing or free-form prose instead of the skeleton. |
| 1 | Ignores the skeleton entirely. |

---

## 5. Reliability (operational — not scored by the LLM judge)
`compare_models.csv` has a fifth score column, `reliability`, that the four-axis
LLM rubric above does **not** cover. It is computed by the harness from how the
run behaved, so a model that crashes or returns an empty/unparseable report is
penalized even if a (missing) report could not be judged:

| Score | Condition |
|---|---|
| 5 | `run_review` returned a non-empty report with a verdict and the judge parsed a score. |
| 3 | Returned a report, but it was empty / had no verdict, or the judge output needed fallback parsing. |
| 1 | The run raised, timed out, or produced no report. |

> ⚠️ **DISCREPANCY (SPEC §12):** the spec table lists `reliability` as a
> `compare_models.csv` column but describes the rubric as four axes only. This
> rubric keeps the four judged axes and defines `reliability` as the operational
> fifth column so the CSV header matches the spec exactly. Flagged in the PR.
