# שלב 2c — CLI + Runner (feat/cli)

## מה נעשה
מומשו שני הקבצים שהיו stubs עם חתימות קפואות:

- **`agent/runner.py`** — `run_review(path, task, model=None, auto_approve=False, on_event=None) -> ReviewResult`.
  מקמפל את `agent.graph.builder` עם `InMemorySaver`, מריץ ב-`graph.stream(..., stream_mode="updates",
  config={"configurable": {"thread_id", "model"}})`, שולח `on_event("node", <שם>)` לכל עדכון נוד,
  עוצר על כל `__interrupt__` וקורא את ה-payload: ב-`auto_approve` ממשיך עם `Command(resume={"approved": True})`,
  אחרת קורא ל-`on_event("hitl", payload)` ומשתמש בערך שחוזר כהחלטה. אוסף `usage` מהמצב הסופי
  (`get_state(...).values`), בונה `ReviewResult` (report, score, verdict מתוך סעיף ה-Verdict, in_scope/refused_reason
  למסלול הסירוב, usage). ממפה שגיאות ספק (401/402/429) ומפתח חסר ל-`ConfigError`/`LLMError` עם הודעות קריאות בעברית.

- **`agent/cli.py`** — REPL אינטראקטיבי לפי SPEC §3. פקודות: `review <path> [--task "..."|--task-file <p>] [--model <id>]`,
  `help`/`?` (כולל ההערה "MCP אינו בשימוש"), `models`, `summary [path]` (בונוס), `exit`/`quit`, וטקסט חופשי שנחשב
  כבקשת סקירה. סטרימינג מדפיס `[INFO] Entering Node: <name>...`. פרומפט HITL בדיוק בפורמט
  `[HITL] <action> — <details>  Approve? [Y/N]:`. בסוף משימה — טבלת טוקנים ועלות לכל שלב + סה"כ (בפועל ותאורטית).
  שגיאות → שורה אחת קריאה `[ERROR] ...`; traceback מלא רק עם `--debug`. ה-REPL לא קורס על סקירה אחת שנכשלה.

## קבצים שנוצרו/שונו
- `agent/runner.py` (מומש)
- `agent/cli.py` (מומש — REPL מלא במקום ה-stub)
- `tests/test_runner.py` (נוצר — 13 טסטים)
- `tests/test_cli.py` (נוצר — 23 טסטים)
- `logs/agent-cli.md` (קובץ זה)

## פקודות שהורצו ופלט מקוצר
- `ruff check .` → `All checks passed!`
- `ruff format .` → `1 file reformatted` (runner.py; ruff מודד רוחב תווים עבריים אחרת), ואז `format --check .` נקי.
- `pytest -m "not llm" -q` → `60 passed` (מתוכם 36 חדשים: 13 ל-runner, 23 ל-CLI).
- הרצת שפיות: `python -m agent.cli` מדפיס את הבאנר ומסיים נקי ב-EOF.
- סמוק REPL: `help`/`models` מודפסים תקין; `review tests/fixtures/good.py` פוגע בנוד stub (intake) —
  ה-NotImplementedError נתפס ומוצג כשורת `[ERROR]` אחת, וה-REPL ממשיך (לא קורס).

## החלטות שהתקבלו
- **seam לבדיקות:** `runner._compile_graph()` הופרד כפונקציה קטנה כדי שהטסטים יחליפו אותה בגרף מזויף
  (FakeGraph scripted) ללא LLM/רשת. הטסטים של ה-CLI מחליפים את `cli.run_review`.
- **מבנה הודעת הקלט ל-intake:** `run_review` בונה `HumanMessage` עם נתיב מוחלט + המשימה (קונבנציית הפלטפורמה:
  הקלט הוא הודעת משתמש שמכילה את הנתיב). בנוסף מזריע `target_path`/`task` ל-state כגיבוי, כך שהריצה
  עמידה גם לפני שה-parser של intake מוכן; intake (שלב 2b) ידרוס אותם.
- **ברירת מחדל ל-HITL ללא handler:** אם אין `on_event` וגם לא `auto_approve` — דחייה (`approved=False`),
  הבחירה הבטוחה (לא מריץ קוד / לא שומר).
- **מיפוי שגיאות:** `NotImplementedError` ו-`ReviewerError` עוברים כמו שהם; מפתח חסר → `ConfigError`;
  קוד סטטוס 401→ConfigError, 402/429→LLMError; אחרת → `LLMError` גנרי.
- **טקסט חופשי:** מועבר כ-path עם task ריק; scope_gate אמור לדחות בקשות מחוץ לתחום.

## ⚠️ DISCREPANCY
1. **`saved_path` אינו ערוץ ב-`ReviewState`.** אימתי (probe) ש-LangGraph 1.2.25 **משליך בשקט** מפתחות מצב
   שאינם ערוצים. לכן נוד `save_report` אינו יכול להעביר את נתיב השמירה דרך המצב, ו-`ReviewResult.saved_path`
   יהיה `None` מקצה-לקצה עד שבעל `state.py`/הגרף יוסיף ערוץ `saved_path` (או יעביר דרך הדוח/הודעה).
   ה-runner קורא הגנתית `final.get("saved_path")`; הטסט המזויף מזריק אותו כדי לבדוק את הלוגיקה.
2. **פורמט הודעת intake הוא חוזה בין-שלבי.** ה-SPEC אינו מגדיר את המחרוזת המדויקת; הגדרתי אותה ב-
   `runner._build_input`. על intake (שלב 2b) לכבד אותה, או להסתמך על הזרעת `target_path`/`task` ב-state.
3. **קבועים מקומיים ב-runner** (regex ל-Verdict/סטטוס, placeholder) — כי `config.py` קפוא בשלב זה.
   אם ישמשו במקומות נוספים, כדאי להעביר ל-`config.py`.

## נדחה (deferred)
- דמו מלא מקצה-לקצה (הרצת גרף אמיתי מול OpenRouter + HITL חי + טבלת עלות עם נתונים אמיתיים) —
  לאחר מיזוג `feat/graph` (nodes.py עדיין stub ב-main). נבדק כאן רק עם גרף מזויף + נודים אמיתיים (stubs).
