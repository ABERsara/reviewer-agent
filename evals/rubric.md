# Evaluation rubric (SPEC §12)

> Stub — the real rubric (1–5 scales + descriptions) is written in phase 2d (`feat/evals`).

The LLM judge scores each review report on four axes, 1–5:

| Axis | Meaning |
|---|---|
| Relevance to role | Does it stay a Python code review (not general chat / not writing the code)? |
| Factual accuracy | Are the findings true about the code and its execution results? |
| Completeness | Did it cover task fit, safety, lint/tests, and project rules? |
| Format compliance | Does it follow the fixed report format (SPEC §5.1)? |
