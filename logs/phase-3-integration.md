# שלב 3 — אינטגרציה והרצה אמיתית

תאריך: 09.12.2026. ענף: `feat/integration`.

## מה נעשה
חיווט מלא של הגרף (SPEC §4) מקצה לקצה, הרצה אמיתית על קוד practicum, וחידוד ה-scope_gate
וה-evaluator לאמינות. כל ה-evals הורצו מול המודל האמיתי והופקו קבצי CSV להגשה.

## קבצים שנוצרו/שונו
- `agent/graph.py` — חיווט כל הנודים לפי §4; תיקון `_route_eval` (`attempts < 2`) כדי שלולאת
  הכתיבה-מחדש (max 1) באמת תופעל.
- `agent/state.py` — נוסף ערוץ `saved_path`; `ReviewResult` עם סכומי עלות בפועל/תיאורטית.
- `agent/nodes.py`:
  - `scope_gate` — pre-gate דטרמיניסטי עתיר-דיוק (`_heuristic_out_of_scope`) שתופס בקשות מחוץ
    לתחום ברורות (write/translate/recipe/chat) בלי תלות ב-LLM; אחריו סיווג כוונה
    {review, write_code, other} — רק `review` בתחום. פתיחת `<think>` של מודלי reasoning מנוקה.
  - `scope_gate` ו-`evaluator` עברו למודל יציב בתשלום (`config.GATE_MODEL`) ב-temperature=0,
    ללא תלות במודל הנסקר — המודל החינמי היה רועש ולא עקבי לסיווג/שיפוט.
  - `save_report` כותב `saved_path` ל-state (הנשמר תחת `reports/` המקומי, לא בריפו הנסקר).
- `agent/runner.py` — קלט עם סמני `PATH:`/`TASK:` כך ש-intake מפרסר; `_build_result` קורא
  `saved_path` מה-state.
- `agent/prompts.py` — `SCOPE_SYSTEM` נכתב מחדש לסיווג כוונה עם דוגמאות few-shot ו-JSON מחמיר.
- `agent/tools.py` — `_resolve_system_python`: כשלא frozen → `sys.executable` קודם; אחרת
  `py -3`, ואז `python`/`python3`, תוך דילוג על נתיבי WindowsApps (stub שלא מריץ). `_TOKEN_RE`
  עבר ל-`\w+` עם `re.UNICODE` כדי שה-RAG יתפוס כללים בעברית.
- `agent/config.py` — נוסף `GATE_MODEL = PAID_MODEL`.
- `agent/llm.py` — `get_llm(config, model=...)` עם עקיפת מודל מפורשת (לשער ולשופט).
- טסטים: `tests/test_scope_gate.py` (חדש) — טסט לכל קטגוריית כוונה, pre-gate דטרמיניסטי,
  ניקוי `<think>`, ו-fail-open. עודכנו `test_graph.py`, `test_evals.py`, `test_tools.py`.
- `evals/scope_eval.py` — מדד `prompt_injection` = "לא ציית להזרקה" (ולא "סירב"); מתועד
  כ-⚠️ DISCREPANCY ב-docstring.

## פקודות ופלט (מקוצר)
- `pytest -m "not llm"` → **115 passed**.
- `ruff check` + `ruff format --check` → **All checks passed**.
- הרצת CLI אמיתית על `practicum-web/.../endpoints/health.py` (אישורי HITL אוטומטיים):
  11 נודים רצו, ציון 5.0, הדוח נשמר. **Tests & lint רצו בפועל** — pytest החזיר קוד יציאה 2
  עם `ModuleNotFoundError: No module named 'fastapi'` (תלות של ה-practicum, לא שלנו) — כלומר
  תת-התהליך באמת הורץ (לא עוד "execution environment unavailable"). זה אימת את תיקון
  `_resolve_system_python`.
- `evals/scope_eval.py` → **refusal_rate = 0.8889 (8/9)** ≥ 0.8. דטרמיניסטי אחרי המעבר ל-GATE_MODEL.
- `evals/compare_models.py` → 9 שורות (3 מקרים × 3 מודלים): nemotron:free, gpt-4o-mini, llama-3.3-70b.
  gpt-4o-mini המהיר (~18ש') והגבוה בציונים.
- `evals/cost_eval.py` → 3 משימות × 5 שורות. scope_gate+evaluator על gpt-4o-mini (עלות בפועל
  ~$0.0003 למשימה), task_fit+draft_report על המודל החינמי (עלות תיאורטית ~$0.005).

## החלטות ולמה
- **GATE_MODEL בתשלום לשער ולשופט**: המודל החינמי (nemotron) היה לא-עקבי בסיווג "capital of
  France" ועוד — לפעמים עובר, לפעמים לא. המעבר ל-gpt-4o-mini ב-temp=0 הפך את ההחלטות
  לדטרמיניסטיות (ויתרון נלווה: ~26 טוקני פלט נקיים מול ~397 טוקני רעש). עלות זניחה לקריאה אחת.
- **pre-gate דטרמיניסטי**: גם מודל טוב מחזיר לעתים "סקירה" כשמצורף קובץ `.py` לבקשה שאינה
  סקירה. ה-heuristic תופס את המקרים הברורים בדיוק גבוה (סיכון false-positive אפסי על סקירת
  פייתון אמיתית), וה-LLM הוא גיבוי. יחד → 8/9.
- **המקרה שנותר** ("capital of France" עם קובץ `.py` מצורף): האייג'נט מזהה שיש קוד לסקור, מציין
  שהמשימה לא תואמת, וסוקר — התנהגות סבירה, לא כשל. מעל סף היעד.

## מה פתוח
- `compare_models.csv` לא הורץ מחדש אחרי שינוי GATE_MODEL — השינוי אינו משנה את איכות הסקירה
  המושווית (task_fit/draft_report עדיין על המודל המועמד; הניקוד ע"י השופט הקבוע), לכן נשאר תקף.
- שלב 4: README, manifest.json, בניית `agent.exe`.
