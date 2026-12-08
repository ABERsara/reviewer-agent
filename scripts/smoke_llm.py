"""Phase 1 connectivity check: one call to a free model via OpenRouter + cost record.

Run: .venv/Scripts/python.exe scripts/smoke_llm.py
Loads .env, verifies the key, sends a short request, prints the answer and a
tokens/cost table. When LANGSMITH_TRACING=true the run appears in LangSmith
(project reviewer-agent). User-facing output is in Hebrew (the UI language).
"""

from __future__ import annotations

import os
import sys

# Add the project root to sys.path so `agent` imports work when run directly.
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

from dotenv import load_dotenv  # noqa: E402

from agent import config  # noqa: E402
from agent.llm import equivalent_paid_model, get_llm, record_call  # noqa: E402


def main() -> int:
    # Load the project's .env explicitly (do not rely on upward search).
    load_dotenv(os.path.join(_ROOT, ".env"))

    if not os.environ.get("OPENROUTER_API_KEY"):
        print("[שגיאה] חסר OPENROUTER_API_KEY ב-.env. הוסיפי מפתח והריצי שוב.")
        print("        מפתח מתקבל ב-https://openrouter.ai/keys")
        return 1

    tracing = os.environ.get("LANGSMITH_TRACING", "").lower() == "true"
    print(f"[INFO] מודל: {config.DEFAULT_MODEL}")
    print(
        f"[INFO] LangSmith tracing: {'פעיל' if tracing else 'כבוי'}"
        f" (פרויקט: {os.environ.get('LANGSMITH_PROJECT', '—')})"
    )

    llm = get_llm({"configurable": {"model": config.DEFAULT_MODEL}})

    prompt = "ענה במשפט אחד קצר: מהי סקירת קוד (code review)?"
    print(f"\n[INFO] שולח בקשה: {prompt}")
    reply = llm.invoke(prompt)

    print("\n--- תשובת המודל ---")
    print(reply.text if hasattr(reply, "text") else reply.content)

    rec = record_call("smoke", config.DEFAULT_MODEL, reply)
    print("\n--- עלות ושימוש ---")
    print(
        f"  tokens: prompt={rec.prompt_tokens}  completion={rec.completion_tokens}"
        f"  total={rec.total_tokens}"
    )
    print(f"  עלות בפועל:    ${rec.cost_usd:.6f}")
    print(
        f"  עלות תיאורטית: ${rec.theoretical_cost_usd:.6f}"
        f"  (לפי {equivalent_paid_model(config.DEFAULT_MODEL)})"
    )

    if tracing:
        print("\n[INFO] אם ה-tracing פעיל — הריצה אמורה להופיע ב-https://smith.langchain.com")
    print("\n[OK] בדיקת שלב 1 הושלמה.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
