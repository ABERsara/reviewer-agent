# שלב 1 — שלד וחיבורים

תאריך: 08.12.2026 · ענף: master (ריפו חדש, `git init`)

## מה נעשה
1. **קריאת חוזה החנות (SafeAI613).** שוכפל הריפו `Safe-Agents` (ענף `claude/stoic-newton-4hwp5c`)
   לתיקייה זמנית מחוץ לפרויקט, ונקראו: `docs/AGENT_CONTRACT.md`, `schemas/manifest.schema.json`,
   ו-`examples/foo-agent/` (graph.py, nodes.py, manifest.json, requirements.txt, fake_llm.py).
   עיקרי המסקנות שמנחות את הבנייה:
   - Stack: `langgraph>=1.0,<2`, `langchain-core>=1.0,<2`, `langchain-openai>=1.0,<2` (LangGraph 1.x).
   - טווח Python בחוזה: `>=3.11,<3.13` → היעד הוא **3.12**.
   - `get_llm(config)` נוצר **בתוך הנוד**, `stream_usage=True`; אין קריאת מפתח/יצירת LLM ב-import.
   - `graph = builder.compile()` בלי checkpointer; ה-CLI מקמפל עם `InMemorySaver`.
   - בלוק `runtime` חובה במניפסט (`manifest_version`, `graph_id`, `graph_entry`, `python`,
     `source_url`, `input_schema`, `default_model`).
   - HITL: `interrupt({"type","action","details"})`, חזרה `{"approved": bool, "edited": ...}`.

2. **Python 3.12.** היו מותקנים רק 3.14 ו-3.15 (מחוץ לטווח). באישור המשתמשת הותקן
   `py install 3.12` → Python **3.12.10**.

3. **venv + התקנה.** נוצר `.venv` על 3.12.10. הותקנו והוקבעו גרסאות נעוצות (`requirements.txt`):
   langgraph 1.2.25, langchain-core 1.9.2, langchain-openai 1.8.8, langsmith 0.16.10,
   python-dotenv 1.2.4, pyflakes 4.1.0, rank-bm25 0.2.2. תלות פיתוח: pytest 9.2.0 (`requirements-dev.txt`).

4. **קבצי שלד.**
   - `.gitignore` — כולל `.env`, `.venv/`, `dist/`, `build/`, `reports/`, וגם `CLAUDE.md` (בקשת המשתמשת).
   - `.env.example` — `OPENROUTER_API_KEY`, `LANGSMITH_API_KEY`, `LANGSMITH_TRACING`, `LANGSMITH_PROJECT`, בלי ערכים.
   - `agent/__init__.py`, `agent/config.py` (מודלים, תמחור, ספים — שמות לפי SPEC §5/§8),
     `agent/llm.py` (`get_llm` + חישוב tokens/עלות בפועל ותיאורטית).
   - `scripts/smoke_llm.py` — בדיקת החיבור. `tests/test_llm.py` — 8 טסטים אופליין לחישוב העלות.

5. **מודלים — אימות מול openrouter.ai/api/v1/models (08.12.2026).** נבדקו מזהים ומחירים בפועל.
   `google/gemma-4-31b-it:free` החזיר 429 (חסום בקצב) ולכן **לא** נבחר. ברירת המחדל:
   `nvidia/nemotron-3.5-super-vl:free` (הגיב, 1M context). מודל בתשלום/שופט: `openai/gpt-4o-mini`.

## פקודות ופלט (מקוצר)
- `py install 3.12` → `Installing Python 3.12.10`; `py -3.12 --version` → `Python 3.12.10`.
- `pytest -q` → `8 passed in 0.13s`.
- import בלי מפתח: `python -c "import agent, agent.config, agent.llm"` → `import OK — no key read at import time`.
- בדיקת חיבור חיה (מודל חינמי, tracing פעיל):
  ```
  [INFO] מודל: nvidia/nemotron-3.5-super-vl:free
  --- תשובת המודל --- סקירת קוד היא בדיקת קוד שנכתב ... לפני שילובו בפרויקט.
  tokens: prompt=35 completion=215 total=250
  עלות בפועל: $0.000000   עלות תיאורטית: $0.000134 (לפי openai/gpt-4o-mini)
  ```
- אימות ה-trace ב-LangSmith (קריאת API לפרויקט): `runs found in project reviewer-agent: 1` — `ChatOpenAI | llm`.

## החלטות ולמה
- **קידוד UTF-8 ל-pip.** בגלל נתיב עברי, pip קרס על cp1252. הפתרון: `PYTHONUTF8=1` בכל קריאות pip/python.
- **הערות ו-docstrings באנגלית** (בקשת המשתמשת, תואם ל-CONTRIBUTING.md); פלט למשתמש נשאר עברית (שפת הממשק).
- **שמות config לפי SPEC** (`PAID_MODEL`, `JUDGE_MODEL`, `EQUIVALENT_PRICING`, `EXEC_TIMEOUT_S`, `MAX_FILES`, `MAX_BYTES`)
  — כדי לא לסתור את ה-source of truth ולמנוע שינויים בהמשך.
- **זהות git מקומית ניטרלית** (`reviewer-agent@users.noreply.github.com`) כדי לא לחשוף את המייל האישי
  בהיסטוריה של ריפו שיהפוך לציבורי. שם/מייל אמיתיים ל-manifest ייקבעו בשלב 5.

## מה לא הצליח / פתוח
- `OPENROUTER_API_KEY` ו-`LANGSMITH_API_KEY` קיימים ב-.env (אומת ב-dotenv). **חסרים** ב-.env של המשתמשת:
  `LANGSMITH_TRACING=true` ו-`LANGSMITH_PROJECT=reviewer-agent` — הוזרקו ידנית לריצת הבדיקה; כדאי להוסיפם
  ל-.env כדי שה-tracing יעבוד אוטומטית ב-CLI (ראו .env.example).
- **סתירה בין PLAN.md ל-SPEC.md** (SPEC נוסף במהלך השלב ומוגדר source of truth): הגדרת שלבים שונה
  (SPEC §15), ו-SPEC מצפה בשלב 1 גם ל-`errors.py`, `state.py`, ruff, ו-CI. לא הורחב היקף על דעת עצמי —
  נדרשת הכרעה של המשתמשת איזה מסמך קובע ואם להרחיב את שלב 1.
- trace של **ריצה מלאה** (גרף) טרם נבדק — קיים רק trace של קריאת LLM בודדת (הגרף נבנה בשלב 2).
