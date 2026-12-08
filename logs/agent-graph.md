# לוג — שלב 2b (feat/graph): גוף הנודים של הגרף

## מה נעשה
מימוש 12 גופי הנודים ב-`agent/nodes.py` לפי SPEC §5 (טבלת reads/writes), מילוי קבועי
הפרומפטים ב-`agent/prompts.py`, ובדיקות קצה-לקצה ב-`tests/test_graph.py` עם מודל LLM מזויף
וכלים מזויפים (ללא רשת). `agent/graph.py` כבר היה מחובר במלואו — לא נגעתי בו.

## קבצים שנוצרו/שונו
- `agent/nodes.py` — מימוש מלא של כל הנודים (היה stub שזרק `NotImplementedError`).
- `agent/prompts.py` — מולאו `SCOPE_SYSTEM`, `TASK_FIT_SYSTEM`, `DRAFT_REPORT_SYSTEM`,
  `EVALUATOR_SYSTEM`, ונוסף `REFUSE_MESSAGE` (טקסט סירוב בעברית למשתמש).
- `tests/test_graph.py` — 7 בדיקות: מסלול תקין (good.py) עד דוח+שמירה, מחוץ-לתחום → refuse,
  dangerous.py דורש אישור הרצה והממצאים מוצגים, דחיית הרצה מדלגת על code_exec, רישום usage לכל
  נוד LLM, ושתי בדיקות intake (קובץ לא-`.py`, נתיב חסר).
- `tests/test_skeleton.py` — **שינוי מינימלי הכרחי** (ראו DISCREPANCY למטה): הבדיקה
  `test_stub_nodes_not_yet_implemented` שהניחה שהנודים עדיין לא ממומשים הוחלפה ב-
  `test_intake_validates_input` (intake זורק `InputError` על קלט ריק).

## החלטות עיקריות
- **LLM לפי הפרומפט, פרסור JSON עמיד במקום `with_structured_output`.** כל נוד LLM קורא
  `get_llm(config)`, מבצע `invoke`, רושם usage מתוך ה-`AIMessage` עצמו (דרישת החוזה:
  `record_call(node, model, ai_message)`), ואז מפרסר. לו השתמשתי ב-`with_structured_output`
  לא הייתה לי גישה ל-`usage_metadata` של ההודעה. `scope_gate` ו-`evaluator` מחזירים JSON,
  ויש פרסר עמיד (`_parse_json`) שמטפל גם ב-```json fences``` וגם ב-{...} באמצע טקסט.
- **צבירת usage.** לשדה `usage` אין reducer ב-State, לכן כל נוד מחזיר את הרשימה הקודמת + הרשומה
  החדשה (`_append_usage`). הנודים רצים בטור בגרף הזה, כך שאין דריסה.
- **הצללת שם `config`.** חתימות הנודים (קפואות) משתמשות בפרמטר בשם `config` שמסתיר את מודול
  `agent.config`. לכן ייבאתי את המודול בשם `appconfig` וכל הקבועים נקראים `appconfig.X`.
- **`risk_level`.** `high` אם יש ממצא מסוג מסוכן (`os_command`, `subprocess`, `eval_exec`,
  `file_delete`); `medium` אם יש ממצאים אחרים (`secret`, `network`); אחרת `low`. סט הסוגים
  המסוכנים הוא קבוע מקומי `_HIGH_RISK_KINDS` כי `config.py` קפוא בשלב זה (ראו DISCREPANCY).
- **`approve_exec` תמיד שואל** (גם כש-`low`), ומציג את הממצאים ב-`details`. התאמה ל-SPEC §5.
- **`save_report`.** ל-State אין שדה `saved_path` (ו-`state.py` מחוץ להרשאות הכתיבה שלי בשלב זה),
  ו-LangGraph מתעלם בשקט ממפתח לא-מוכר שנוד מחזיר (נבדק). לכן הנתיב מדווח כהודעת `AIMessage`
  ("Report saved to: ..."); ה-runner בשלב 2c יקרא אותו משם.
- **פרומפטים בלבד ב-`prompts.py`.** בנודים מורכב רק טקסט-נתונים (ערכי State), לא הנחיות.

## פקודות שהורצו (פלט מקוצר)
- `ruff check .` → `All checks passed!`
- `ruff format --check .` → `23 files already formatted`
- `pytest -m "not llm" -q` → `31 passed`
- `pytest tests/test_graph.py -q` → `7 passed`
- ייבוא ללא מפתח: `OPENROUTER_API_KEY` הוסר ואז `import agent.graph, agent.nodes` → `import ok`.

## ⚠️ DISCREPANCY / פריטים פתוחים
1. **לולאת השכתוב החסומה לא תופעל כפי שמצויר.** המסלול הקפוא ב-`graph.py`:
   `score < EVAL_MIN_SCORE and attempts < 1`. `evaluator` מגדיל `attempts` לפי הוראת המשימה,
   כך שאחרי ההערכה הראשונה `attempts == 1` וה-`attempts < 1` כבר שקרי — לכן לעולם לא יתבצע
   שכתוב (off-by-one). שמרתי על הגדלת `attempts` כנדרש ולא נגעתי ב-`graph.py`. **המלצה לשלב
   האינטגרציה:** לשנות את המסלול ל-`attempts <= 1`, או להעביר את ההגדלה ל-`draft_report`.
   ההתנהגות הנוכחית בטוחה (ממשיכים ל-`approve_save`), פשוט ללא שכתוב אוטומטי.
2. **עדכון `tests/test_skeleton.py`.** חרג מרשימת "כתוב רק את X", אך היה הכרחי: הבדיקה הקודמת
   טענה שהנודים לא ממומשים, בדיוק מה ששלב זה מבטל. השינוי מינימלי (בדיקה אחת) ולא נגע בקבצים של
   סוכנים אחרים.
3. **`_HIGH_RISK_KINDS` כקבוע מקומי** ב-`nodes.py` במקום ב-`config.py` (קפוא בשלב זה). כדאי
   להעביר ל-`config.py` באינטגרציה.
4. **זיהוי prompt-injection בקוד הנסקר.** `scope_gate` קורא את ההודעה/המשימה בלבד (לפי הטבלה),
   ולא את תוכן הקבצים, ולכן אינו חוסם הנחיות המוחבאות בתוך הקוד. נודי ה-LLM האחרים מתייחסים
   לתוכן הקבצים כנתונים בלבד. ניתן לחזק בשלב מאוחר יותר.

## נדחה לאינטגרציה (שלב 3)
- הרצת קצה-לקצה מול LLM אמיתי (OpenRouter) ומול `agent/tools.py` האמיתי מתבצעת לאחר מיזוג
  ענפי `feat/tools` ו-`feat/graph`. הבדיקות כאן משתמשות במזויפים בלבד (ללא רשת, ללא מפתח).
