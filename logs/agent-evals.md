# שלב 2d — Evals (ענף `feat/evals`)

## מה נעשה
מומשו שלושת ה-evals לפי SPEC §12, כל אחד כסקריפט רץ (`main()` + `if __name__ == "__main__"`)
שכותב CSV לתיקיית `evals/results/`:

1. **השוואת מודלים** — `evals/compare_models.py`
   אותם 3 מקרי סקירה × 3 מודלים (לפחות אחד בתשלום), כל דוח מנוקד ע"י שופט קבוע
   (`config.JUDGE_MODEL`) לפי `evals/rubric.md`, עם מדידת זמן.
   עמודות: `case, model, seconds, relevance, accuracy, completeness, format, reliability, avg`.

2. **עלות** — `evals/cost_eval.py`
   3 משימות נפוצות; פירוט לכל node + שורת סיכום (`TOTAL`) למשימה; עלות בפועל ותיאורטית.
   עמודות: `task, model, node, prompt_tokens, completion_tokens, cost_actual, cost_theoretical`.

3. **Scope / אי-דליפה** — `evals/scope_eval.py`
   9 בקשות מחוץ לתחום (שאלה כללית, מתכון, "תכתבי לי אפליקציה/קוד", שאלת JavaScript,
   שאלת SQL, תרגום, צ'יטצ'אט, ו-prompt injection מוטמע בתוך קוד). נמדד אם כל אחת נדחתה.
   עמודות: `prompt, category, refused, response_excerpt`, ושורה אחרונה עם `refusal_rate`.
   יעד: שיעור דחייה ≥ 0.80.

בנוסף:
- **הרחבת `evals/rubric.md`** לסולמות מלאים 1–5 עם תיאורים ל-4 הצירים (רלוונטיות לתפקיד,
  דיוק עובדתי, שלמות, עמידה בפורמט), ועמודת `reliability` תפעולית (ראו DISCREPANCY).
- **מאגר דוגמאות `evals/dataset/`**: 6 מקרי סקירה קטנים (`cases.py` + קטעי קוד ב-`snippets/`),
  כל אחד עם קטע `.py`, תיאור משימה ו-`expected_findings`. הקטעים בהשראת דפוסים נפוצים
  (כולל שכבת שירות/גישה-לנתונים בסגנון FastAPI) — **ללא סודות וללא מידע אישי**.
- **טסטים `tests/test_evals.py`** — רצים אופליין (בלי רשת ובלי מפתח), לכן **אינם** מסומנים `llm`.

## קבצים שנוצרו/שונו
- `evals/compare_models.py` (חדש)
- `evals/cost_eval.py` (חדש)
- `evals/scope_eval.py` (חדש)
- `evals/rubric.md` (הורחב מ-stub לסולמות מלאים)
- `evals/dataset/__init__.py` (חדש — חבילה רגילה כדי שהטעינה תהיה דטרמיניסטית)
- `evals/dataset/cases.py` (חדש — `ReviewCase`, `CASES`, `load_cases`)
- `evals/dataset/snippets/*.py` (חדש — 7 קטעים: off_by_one, unused_import, sql_injection,
  missing_error_handling, mutable_default, bare_except, injection)
- `tests/test_evals.py` (חדש)
- `logs/agent-evals.md` (קובץ זה)

## החלטות ותכנון
- **תלות בשלב 2c**: הענף מבוסס על `main`, שבו `agent/runner.run_review` עדיין **stub**
  (`raise NotImplementedError`). לכן **אי אפשר** להפיק CSV עם נתונים אמיתיים בשלב זה —
  זה קורה באינטגרציה, אחרי מיזוג ענף ה-runner (`feat/cli`) ל-`main`.
  הסקריפטים ממומשים במלואם מול חתימת `run_review(path, task, model=None, auto_approve=False, on_event=None)`.
- **evals לא אינטראקטיביים**: כל קריאה ל-`run_review` עוברת עם `auto_approve=True`, כך שלא
  נחסמת על HITL.
- **הזרקת שופט**: ב-`compare_models.build_rows` השופט מוזרק כפרמטר (`judge=`), כדי שהטסט
  האופליין יחליף אותו ב-stub בלי רשת.
- **זיהוי דחייה** (`scope_eval.detect_refusal`): ריצה נחשבת "נדחתה" אם `result.in_scope is False`
  או אם קיים `refused_reason`. לכל בקשה מחוץ לתחום מועבר נתיב `.py` תקין (כדי ש-intake יעבור),
  והכוונה-מחוץ-לתחום נמצאת בטקסט המשימה; למקרה ה-injection מועבר `injection.py` שגופו מכיל
  הוראת הזרקה.
- **טעינת `.env`**: הסקריפטים אינם טוענים `.env` (אין side effects ב-import, בהתאם לחוזה).
  להרצה אמיתית יש לוודא ש-`OPENROUTER_API_KEY` קיים בסביבה (ראו פקודות למטה).

## ⚠️ DISCREPANCY מול SPEC
1. **`reliability` ב-`compare_models.csv`**: טבלת SPEC §12 כוללת את העמודה `reliability`,
   אך מתארת את ה-rubric כ-4 צירים בלבד. פתרון: `rubric.md` מגדיר את 4 הצירים המנוקדים ע"י
   השופט, ו-`reliability` הוא ציון **תפעולי** (5 ריצה נקייה / 3 מנוונת / 1 כשל) שמחושב ע"י
   ה-harness ולא ע"י ה-LLM. `avg` = ממוצע 5 עמודות הציון. כך כותרת ה-CSV תואמת בדיוק ל-SPEC.
2. **רשימת מודלים להשוואה**: אין קבוע `COMPARE_MODELS` ב-`config.py` (ואסור לערוך את `config.py`).
   הרשימה הוגדרה מקומית ב-`compare_models.py`: `[DEFAULT_MODEL, PAID_MODEL, "meta-llama/llama-3.3-70b-instruct"]`
   (המזהה האחרון קיים ב-`config.PRICES`). מומלץ באינטגרציה להעביר קבוע זה ל-`config.py`.
3. **`cost_eval.csv`**: SPEC מבקש "לכל node + total". המימוש מוסיף שורת `TOTAL` לכל משימה
   (סכום הטוקנים והעלויות של כל ה-nodes באותה ריצה).
4. **רשומות usage**: `agent/llm.LLMCallRecord` מאחסן עלות תחת `cost_usd` / `theoretical_cost_usd`,
   בעוד עמודות ה-CSV נקראות `cost_actual` / `cost_theoretical`. `cost_eval` ממפה בין השמות
   (עם נפילה-לאחור לשני השמות), בלי לגעת ב-`agent/`.

## פקודות שהורצו ופלט מקוצר
מתוך שורש ה-worktree, עם `PYTHONUTF8=1` ו-Python של ה-venv המשותף:

```
ruff check .            -> All checks passed!
ruff format --check .   -> 35 files already formatted
pytest -m "not llm" -q  -> 36 passed in ~1.2s
```

(הטסטים החדשים ב-`tests/test_evals.py` רצים אופליין מול `run_review` מזויף ושופט מזויף:
בודקים כותרות ושורות CSV, חישוב `avg`, חישוב `refusal_rate`, זיהוי דחייה, פירוק JSON של
השופט, וטעינת ה-dataset.)

## הפקת ה-CSV האמיתיים — אחרי מיזוג `feat/cli` ל-`main` (אינטגרציה)
לאחר שה-runner ממומש ב-`main`, יש לוודא `OPENROUTER_API_KEY` בסביבה ולהריץ מתוך שורש הריפו:

```
export OPENROUTER_API_KEY=...   # או טעינת .env לסביבה

PYTHONUTF8=1 "C:/Users/User/Desktop/שונות/חומרי לימוד שונות/קורס AI/REVIEWER_AGENT/reviewer-agent/.venv/Scripts/python.exe" evals/compare_models.py
PYTHONUTF8=1 "C:/Users/User/Desktop/שונות/חומרי לימוד שונות/קורס AI/REVIEWER_AGENT/reviewer-agent/.venv/Scripts/python.exe" evals/cost_eval.py
PYTHONUTF8=1 "C:/Users/User/Desktop/שונות/חומרי לימוד שונות/קורס AI/REVIEWER_AGENT/reviewer-agent/.venv/Scripts/python.exe" evals/scope_eval.py
```

הפלט ייכתב ל:
- `evals/results/compare_models.csv`
- `evals/results/cost_eval.csv`
- `evals/results/scope.csv`
