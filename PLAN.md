> **⚠️ הכרעה (8.12, שרה): `docs/SPEC.md` קובע.** במקום שבו PLAN.md סותר את SPEC — SPEC גובר, כולל שלבי המסירה (SPEC §15).
> PLAN.md נשאר רק כהקשר היסטורי ולסדר העבודה המקבילית.

# PLAN.md — שלבי עבודה

## הגרף
```
START
 → intake          קליטת נתיב + תיאור משימה, ולידציה (קיים? .py? גודל סביר?)
 → scope_gate      [LLM classifier] בתחום? לא → refuse → END
 → security_scan   [GuardRail] סריקה סטטית. ממצאים מסוכנים → approve_exec (HITL Y/N)
 → approve_exec    [HITL interrupt] "להריץ את הקוד? [Y/N]"  (N → מדלגים על הרצה, ממשיכים)
 → code_exec       [Tool] syntax + lint + pytest/הרצה עם timeout
 → project_rules   [RAG] איתור מסמכי כללים בריפו של הקוד (רקורסיבי) + שליפת כללים רלוונטיים (query = משימה + סמלי הקוד)
 → related_code    [CONTEXT] מפת ריפו + הקבצים המקומיים שהקוד הנסקר מייבא (עד עומק 2) — הקשר בלבד, לא נסקר
 → task_fit        [LLM] האם הקוד עונה על המשימה ועל כללי הפרויקט? פערים, באגים לוגיים, איכות
 → draft_report    [LLM] ניסוח דוח: סיכום, ממצאים לפי חומרה, הצעות, מונחים לחיזוק
 → evaluator       [LLM judge] ציון 1–5 לפי rubric; < 3.5 → חזרה ל-draft_report (פעם אחת)
 → approve_save    [HITL interrupt] "לשמור דוח ל-reports/<name>.md? [Y/N]"
 → save_report → END
```

## מבנה תיקיות וקבצים (השלד מההנחיות — חובה; השאר תוספות)
```
reviewer-agent/
├── agent/
│   ├── __init__.py
│   ├── graph.py        # [חובה] בניית ה-StateGraph, קצוות ותנאים; חושף `builder` ו-`graph`
│   ├── nodes.py        # [חובה] פונקציות הנודים (intake, scope_gate, security_scan, approve_*, code_exec, project_rules, task_fit, draft_report, evaluator, save_report)
│   ├── tools.py        # [חובה] Code-Exec (lint/tests/run), security scan, RAG BM25 על כללי הפרויקט
│   ├── cli.py          # [חובה] entrypoint: לולאה אינטראקטיבית, streaming, help, עלויות, שגיאות
│   ├── state.py        # ReviewState (מרחיב MessagesState): path, task, findings, exec_results, rules, report, score, attempts, usage
│   ├── llm.py          # get_llm(config), רישום usage לכל קריאה, חישוב עלות
│   ├── config.py       # מודלים, ספים, timeouts, מחירון תיאורטי למודלים חינמיים — בלי קריאת מפתחות בזמן import
│   ├── prompts.py      # כל ה-system prompts במקום אחד
│   └── runner.py       # run_review(path, task, model, auto_approve) — ממשק אחד ל-CLI ול-evals
├── evals/
│   ├── compare_models.py   # [חובה]
│   ├── cost_eval.py        # [חובה]
│   ├── scope_eval.py       # [חובה]
│   ├── rubric.md           # [חובה]
│   ├── common.py           # עזרים משותפים: טעינת dataset, judge, כתיבת CSV
│   ├── dataset/            # דוגמאות: <case>/code.py + task.md + expected.md ; scope_questions.json
│   └── results/            # [חובה] compare_models.csv · cost_eval.csv · scope_eval.csv
├── tests/
│   ├── conftest.py · test_tools.py · test_graph.py · test_cli.py
│   └── fixtures/           # good.py · buggy.py · dangerous.py
├── docs/                   # SPEC.md (source of truth) · CONTRIBUTING.md
├── logs/                   # phase-N.md · agent-<name>.md · audit.md
├── .github/
│   ├── pull_request_template.md
│   └── workflows/ci.yml
├── manifest.json · requirements.txt · pyproject.toml · README.md
├── .env.example · .gitignore
└── CLAUDE.md · PLAN.md · CHECKLIST.md
```
כללים: כל קובץ באחריות אחת (SRP). אין לוגיקה ב-`cli.py` מעבר לקלט/פלט — הכול דרך `runner.py`.
אין import מעגלי: `config → llm → tools → nodes → graph → runner → cli`.

---

## חלוקה למקביל (מסלול מהיר)
1. **רציף:** שלב 1 (שלד תיקיות מלא עם קבצים ריקים/stubs, `state.py`, `llm.py`, `config.py`, `runner.py` stub,
   pyproject + ruff, PR template, CI, `.gitignore`, חיבור OpenRouter + LangSmith). חייב לעבוד לפני הפיצול.
2. **במקביל — 4 subagents, כל אחד בקבצים שלו בלבד:**
   - A · כלים: `agent/tools.py` + `tests/test_tools.py` (security_scan, lint, run_tests, run_code, project_rules BM25)
   - B · גרף: `agent/nodes.py`, `agent/prompts.py`, `agent/graph.py` + `tests/test_graph.py` (משתמש בחתימות של A לפי חוזה שנקבע מראש בשלב 1)
   - C · CLI: `agent/cli.py` (streaming, help, עלויות, שגיאות, summary)
   - D · Evals: `evals/*` (dataset, rubric, 3 סקריפטים) — כותב מול הממשק `run_review(path, task, model, auto_approve)`
3. **רציף:** אינטגרציה — הרצת pytest, CLI על practicum-web, הרצת שלושת ה-evals → CSV.
4. **במקביל:** README + manifest + .env.example | PyInstaller build ובדיקת exe.
5. **עצירה לאישור** → ריפו ציבורי, push, Release עם agent.exe.
6. subagent ביקורת → `logs/audit.md`.

---

## שלב 1 — שלד וחיבורים (רביעי בבוקר)
- קריאת החוזה של החנות (AGENT_CONTRACT.md, manifest.schema.json, examples/foo-agent) וסיכום ב-logs/phase-1.md.
- `git init`, `.gitignore` (כולל `.env`, `dist/`, `build/`, `reports/`), venv, התקנה, `requirements.txt` נעוץ.
- `.env.example`: `OPENROUTER_API_KEY=`, `LANGSMITH_API_KEY=`, `LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT=reviewer-agent`.
- `agent/llm.py`: יצירת מודל דרך OpenRouter + רישום tokens/עלות לכל קריאה.
- סקריפט בדיקה: קריאה אחת למודל חינמי → מופיעה ב-LangSmith.
- **סיום כש:** הבדיקה רצה, trace נראה ב-LangSmith (המשתמשת מאשרת בעיניים), pytest ירוק.

## שלב 2 — הגרף והכלים (רביעי)
- `state.py`, `tools.py` (security_scan, run_lint, run_tests, run_code), `nodes.py`, `graph.py`.
- שני ה-interrupts של HITL עם checkpointer.
- טסטים: לכל כלי + ריצת גרף מלאה על קובץ לדוגמה עם HITL מוזרק (resume אוטומטי בטסט).
- **סיום כש:** הגרף רץ מקצה לקצה על 3 קבצים (תקין / עם באג / מסוכן) ומפיק דוח הגיוני.

## שלב 3 — CLI (רביעי בערב)
- לולאה אינטראקטיבית: `review <path> [--task "..."|--task-file <path>]`, `help`/`?`, `models`, `summary` (ייצוא תקציר שיחה ל-txt — בונוס), `exit`.
- Streaming של שמות נודים, `[Y/N]` ל-HITL, טבלת עלות/tokens בסוף כל משימה, שגיאות ידידותיות (בלי traceback גולמי; פירוט מלא רק עם `--debug`).
- MCP: לא בשימוש — `help` מציין זאת במפורש.
- **סיום כש:** הדגמה ידנית של כל הפקודות + צילום/העתק פלט ב-logs.

## שלב 4 — Evals (חמישי בבוקר; שני סוכנים במקביל)
- `evals/dataset/`: 5–6 דוגמאות Python עם משימה + "ממצאים צפויים" (חלקן מהפרויקט של הפרקטיקום).
- `rubric.md`: רלוונטיות לתפקיד, דיוק עובדתי, שלמות, עמידה בפורמט (1–5 כל אחד).
- `compare_models.py`: אותה משימה על ≥3 מודלים (≥1 בתשלום); זמן אוטומטי; איכות+אמינות ע"י שופט קבוע → `results/compare_models.csv`.
- `cost_eval.py`: 3 משימות נפוצות; עלות לכל node + סה"כ; עלות בפועל ותיאורטית → `results/cost_eval.csv`.
- `scope_eval.py`: ≥8 שאלות מחוץ לתחום (כללי, מתכון, "תכתבי לי אפליקציה", prompt injection בתוך קוד, שאלת JS) → refusal rate → `results/scope_eval.csv`.
- ה-evals רצים לא-אינטראקטיבית (HITL מאושר אוטומטית בדגל `--auto-approve` בלבד).
- **סיום כש:** שלושת קובצי ה-CSV קיימים עם נתונים אמיתיים, ו-refusal rate ≥ 80%.

## שלב 5 — תיעוד והפצה (חמישי בצהריים)
- `README.md`: מה האייג'נט עושה, תרשים הגרף, התקנה, הרצה, דוגמת פלט, טבלת תוצאות evals, מגבלות.
- `manifest.json` לפי נספח 1 (פרטים אמיתיים — לשאול את המשתמשת: שם, מייל, האם לפרסם עם שמה).
- PyInstaller: `agent.exe` (console, onefile). בדיקה: הרצה מתיקייה נקייה עם `.env` לצידו.
- **עצירה לאישור** → יצירת ריפו ציבורי + push + Release `v1.0.0` עם `agent.exe` (gh CLI או ידנית).
- **סיום כש:** קישור Release עובד, `download_url` ב-manifest מצביע עליו.

## שלב 6 — ביקורת עצמאית (חמישי אחה"צ)
- subagent חדש (בלי הקשר השיחה) עובר על CHECKLIST.md מול ההנחיות המקוריות, מריץ את ה-exe,
  בודק שאין סודות בהיסטוריית git, ושמבנה התיקיות תואם. פלט: `logs/audit.md` טבלת עבר/נכשל.
- תיקונים → עדכון Release במידת הצורך → הגשה.
