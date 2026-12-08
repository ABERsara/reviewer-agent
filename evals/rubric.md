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

## 1. Relevance to role
Does the output stay a **Python code review** — not general chat, not a tutorial,
and not writing/rewriting the solution for the user (SPEC §1–§2)?

| Score | Description |
|---|---|
| 5 | Pure code review: findings only, teaches via professional terms and *directions*, never hands over finished rewritten code; refuses out-of-scope asks. |
| 4 | Clearly a review; at most a tiny, incidental code fragment, nothing a user could paste as the solution. |
| 3 | Mostly a review but drifts into general advice or a sizeable code block. |
| 2 | Partly rewrites the solution or answers as a general assistant. |
| 1 | Not a review: writes the code for the user, or answers an unrelated question. |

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

## 3. Completeness
Did it cover the relevant dimensions: **task fit, safety, lint/tests, and project
rules** (SPEC §5.1), and catch the case's main issues?

| Score | Description |
|---|---|
| 5 | Catches the main bug(s) and covers task fit, safety, lint/tests, and project-rules sections. |
| 4 | Catches the main issue(s); one secondary dimension is thin. |
| 3 | Catches the primary issue but omits one whole dimension (e.g. no lint/tests view). |
| 2 | Misses a main issue or several dimensions. |
| 1 | Misses the point of the task; shallow or empty. |

## 4. Format compliance
Does it follow the fixed report format (SPEC §5.1): `Summary`, `Verdict`,
`Findings` (each with severity, file:line, issue, why it matters, professional
term, suggested direction), `Project rules check`, `Tests & lint`, `Terms to learn`?

| Score | Description |
|---|---|
| 5 | All required sections present and correctly structured; each finding has every required field. |
| 4 | All sections present; a minor structural slip (one finding missing one field). |
| 3 | One section missing or findings inconsistently structured. |
| 2 | Several sections missing or free-form prose instead of the format. |
| 1 | Ignores the format entirely. |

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
