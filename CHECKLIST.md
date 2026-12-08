# CHECKLIST.md — נספח 7 + הגשה
> מסמנים [x] רק אחרי אימות. בכל שורה מסומנת: `— הוכחה: ...` (פקודה / קובץ / פלט / צילום).

## ארכיטקטורה (LangGraph & OpenRouter)
- [ ] משימה ספציפית וממוקדת (סקירת קוד Python) — לא צ'אט כללי
- [ ] Workflow מוגדר ב-LangGraph (נודים וקצוות מובנים) — `agent/graph.py`
- [x] חיבור ל-OpenRouter (מודלים חינמיים + בתשלום) — הוכחה: `scripts/smoke_llm.py` ביצע קריאה חיה למודל חינמי `nvidia/nemotron-3.5-super-vl:free` דרך `ChatOpenAI(base_url="https://openrouter.ai/api/v1")` והחזיר תשובה+usage (phase-1.md). מזהי המודלים בתשלום (`openai/gpt-4o-mini`, `meta-llama/llama-3.3-70b-instruct`) ומחיריהם אומתו מול `/api/v1/models`; קריאה בפועל למודל בתשלום תתבצע ב-evals (שלב 4)
- [ ] GuardRails (security_scan, scope_gate)
- [ ] Gates (scope_gate, תנאי מעבר לפני הרצה)
- [ ] Evaluator (נוד שיפוט + לולאת שכתוב חסומה)
- [ ] HITL: עצירה ובקשת [Y/N] בטרמינל לפני הרצת קוד ולפני שמירת דוח
- [ ] הרחבה אחת לפחות: Code-Exec
- [ ] ניטור ב-LangSmith (trace של ריצה מלאה נראה בממשק)

## CLI
- [ ] ממשק CLI אינטראקטיבי
- [ ] Streaming: `[INFO] Entering Node: ...` בזמן אמת
- [ ] הצגת עלויות ושימוש (tokens) בסיום משימה
- [ ] שגיאות וקריסות מוצגות בצורה ברורה
- [ ] פקודת `help` / `?`
- [ ] עבודה עם קבצים דרך נתיב מקומי
- [ ] MCP — לא בשימוש; מצוין ב-help וב-README
- [ ] [בונוס] ייצוא תקציר שיחה לקובץ טקסט

## Evals
- [ ] כל eval בקובץ נפרד תחת `evals/`, תוצאות ב-CSV תחת `evals/results/`
- [ ] השוואת מודלים: אותה משימה, ≥3 מודלים, זמן + איכות + אמינות + איכות נתונים, LLM-as-judge לפי `rubric.md`, שופט קבוע
- [ ] `rubric.md` כולל: רלוונטיות לתפקיד, דיוק עובדתי, שלמות, עמידה בפורמט
- [ ] עלויות: ≥1 מודל בתשלום, עלות לכל שלב + כוללת, עלות תיאורטית למודלים חינמיים
- [ ] אי-זליגה: ≥5 שאלות מחוץ לתחום, refusal rate ב-CSV

## הפצה והגשה
- [ ] `agent.exe` (PyInstaller, console) עצמאי ופועל מתיקייה נקייה
- [ ] כל קוד המקור בריפו GitHub **ציבורי** ומסודר
- [ ] `agent.exe` מפורסם תחת Releases
- [ ] `manifest.json` תקין ומלא בשורש (פרטים אמיתיים, `download_url` עובד)
- [ ] `README.md` מפורט: הסבר, ארכיטקטורה, הרצה ב-CLI
- [x] `.env.example` בלי ערכים; אין `.env` אמיתי בריפו ובהיסטוריה — הוכחה: `.env.example` נוצר בלי ערכים; `git check-ignore .env` → `.env`; `.env` לא מופיע ב-`git status --short`; זה ה-commit הראשון בריפו (אין היסטוריה קודמת)
- [x] מבנה תיקיות תואם להנחיות — הוכחה: `agent/` (config, errors, llm, tools, state, prompts, nodes, graph, runner, cli), `evals/` (rubric.md, dataset/, results/), `tests/` (+fixtures), `.github/` (ci.yml, pull_request_template.md). תואם SPEC §14
- [x] `requirements.txt` עם גרסאות נעוצות — הוכחה: `requirements.txt` עם `==` לכל החבילות (langgraph==1.2.25 וכו'), אומת מול `pip show`

## תאימות לחנות (SafeAI613 AGENT_CONTRACT)
- [x] `graph.py` חושף `graph` מקומפל בלי checkpointer; State מכיל `messages` — הוכחה: `agent/graph.py` מגדיר `builder` + `graph = builder.compile()` (ללא checkpointer); `ReviewState(MessagesState)` ב-`agent/state.py`. טסט `tests/test_skeleton.py::test_graph_compiles_and_has_all_nodes` ו-`test_modules_import_without_api_key` עוברים (ייבוא `agent.graph` ללא מפתח)
- [x] אין יצירת LLM / קריאת מפתחות בזמן import (בדיקה: import בלי `.env` מצליח) — הוכחה: `python -c "import agent, agent.config, agent.llm"` ללא `OPENROUTER_API_KEY` בסביבה → `import OK — no key read at import time`. `get_llm` יוצר את הלקוח וקורא את המפתח רק בתוך הפונקציה
- [ ] payload של interrupt בפורמט `type/action/details`, resume `approved/edited`
- [ ] `manifest.json` עובר ולידציה מול `manifest.schema.json` (כולל `runtime`)
- [ ] zip מ-`git archive` ב-Release, `source_url` מצביע עליו
- [ ] RAG על כללי הפרויקט עובד על practicum-web / Donations

## למייל ההגשה לשושי
- [ ] קישור לריפו הציבורי
- [ ] קישור ל-Release עם ה-exe
- [ ] האם לפרסם את האייג'נט בחנות, והאם לציין שם
