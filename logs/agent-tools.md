# שלב 2a — כלים (feat/tools)

## מה נבנה
מימוש מלא של כל הפונקציות ב-`agent/tools.py` לפי SPEC §6. כל הכלים הם פונקציות טהורות
(ללא קריאות LLM, ללא הדפסות, ללא רשת משל עצמן). היחידים שמריצים תת-תהליך הם
`run_tests`/`run_code` — וזה הלב של Code-Exec: הם רצים רק על עותק זמני ועם timeout.

### הפונקציות
- **`security_scan(files)`** — סריקה סטטית בלבד (AST + regex), אף פעם לא מריצה קוד.
  מחזירה רשימת ממצאים `{file, line, kind, snippet}`. סוגי ממצא:
  - `secret` — השמה לשם שמכיל KEY/TOKEN/SECRET/PASSWORD עם מחרוזת, וגם תבניות ספק
    (`sk-or-…`, `lsv2_…`, `ghp_…`, `sk-…`, `AKIA…`) לפי regex על הטקסט הגולמי.
  - `os_command` (`os.system`/`os.popen`), `subprocess` (כל `subprocess.*`),
    `eval_exec` (`eval(`/`exec(`), `file_delete` (`shutil.rmtree`/`os.remove`/`os.unlink`),
    `network` (קריאה ששורש המודול שלה הוא `urllib`/`requests`/`socket`/`http`/`httpx`/`aiohttp`).
  - קובץ שלא מתפרסר כ-Python עדיין נסרק ב-regex לאיתור סודות (לא קורס).
- **`run_syntax_check(file)`** — `compile()` מובנה (עובד גם בתוך ה-exe). מחזיר `{ok, errors}`.
- **`run_lint(file)`** — `pyflakes.api.check` עם Reporter מותאם שאוסף הודעות במקום להדפיס.
  מחזיר `{ok, warnings}`. מזהה את ה-`import math` המיותר ב-`buggy.py` (pyflakes מתעלם מ-`# noqa`).
- **`run_tests(target_path, timeout)` / `run_code(target_path, timeout)`** — מעתיקים את הקוד
  ל-`TemporaryDirectory`, מריצים בתת-תהליך עם מפרש המערכת ו-timeout. פלט מנורמל:
  `{"status": "ok"|"failed"|"timeout", "stdout", "stderr", "returncode"}`; בלי מפרש → `{"status":"skipped","reason":…}`.
- **`find_rule_docs(path)`** — מטפס כלפי מעלה עד שורש הריפו (תיקייה עם `.git`), אוסף
  `CONTRIBUTING.md`/`CHECKLIST.md`/`SPEC.md`/`README.md` מהשורש ומ-`docs/`. מחזיר נתיבים מוחלטים.
- **`retrieve_rules(query, docs, k=5)`** — פיצול כל מסמך ל-chunks לפי כותרות Markdown,
  BM25 (`rank_bm25.BM25Okapi`) על ה-chunks, מחזיר top-k `[{doc, heading, text, score}]`.
  המטוקנייזר הוא `re.compile(r"\w+", re.UNICODE)` — תומך בעברית (לא ASCII בלבד), כך
  שקובצי כללים בעברית (CHECKLIST.md, וכללי הפרקטיקומים) מאונדקסים ונשלפים כראוי.

## קבצים
- `agent/tools.py` — מימוש (שונה מהסטאב).
- `tests/test_tools.py` — חדש, 24 טסטים שמכסים את כל הכלים ואת שלושת ה-fixtures.
- `logs/agent-tools.md` — הקובץ הזה.

## פקודות שהורצו (פלט מקוצר)
- `ruff check .` → `All checks passed!`
- `ruff format --check .` → `23 files already formatted`
- `pytest tests/test_tools.py -m "not llm" -q` → `24 passed`
- `pytest -m "not llm" -q` (כל החבילה) → `48 passed`

## החלטות
- **פתרון מפרש Python** בעזרת helper `_resolve_system_python()`:
  `shutil.which("python") or shutil.which("python3") or sys.executable`. ב-exe קפוא
  (`sys.frozen`) לא משתמשים ב-`sys.executable` כי שם הוא ה-exe עצמו ולא מפרש.
- הטסטים של `run_tests`/`run_code` עושים monkeypatch ל-`_resolve_system_python` כדי
  לבדוק דטרמיניסטית גם את הענף "רץ" (מחזיר `sys.executable`) וגם את ענף ה-`skipped`
  (מחזיר `None`) — כך הם ירוקים בכל מכונה, כולל CI לינוקסי.
- מניעת כפילויות ב-`security_scan` לפי מפתח `(file, line, kind)`; מיון יציב של הממצאים.
- `run_code` על תיקייה מחזיר `skipped` (אין מודול כניסה יחיד); מריץ רק קובץ בודד.

## ⚠️ DISCREPANCY
- SPEC §6 כותב שה-timeout הוא `config.EXEC_TIMEOUT_S`, אך חתימות הסטאב של
  `run_tests`/`run_code` הן `(target_path, timeout)` **בלי ערך ברירת מחדל**, והחתימות
  מוקפאות (HARD RULE). לכן לא הוספתי default; הקורא (נוד code_exec בשלב 2b) יעביר
  את `config.EXEC_TIMEOUT_S` במפורש. תועד כאן במקום לשנות חתימה.

## נדחה / הערות
- אין צרכן אמיתי לכלים עדיין בריפו — הם ייקראו מ-`agent/nodes.py` בשלב 2b (`feat/graph`).
  זה מתועד כ-"צרכן ב-PR/branch עתידי".
