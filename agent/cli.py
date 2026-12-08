"""Interactive CLI (SPEC §3). Input/output only — no review logic lives here.

Loads the environment in ``main()`` (never at import), shows a banner, and runs
the command loop. The command loop itself is implemented in phase 2c
(``feat/cli``); this skeleton loads env, prints the banner and exits cleanly.
User-facing text is in Hebrew (the UI language).
"""

from __future__ import annotations

import os
import sys

from dotenv import load_dotenv

BANNER = (
    "Reviewer Agent — סוקר קוד Python (סקירה בלבד, לא כותב קוד במקומך).\n"
    "הקלידי 'help' לרשימת הפקודות. MCP אינו בשימוש בגרסה זו."
)


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m agent.cli`` and for the packaged exe."""
    load_dotenv()
    print(BANNER)

    if not os.environ.get("OPENROUTER_API_KEY"):
        print("[ERROR] חסר OPENROUTER_API_KEY — הוסיפי אותו ל-.env (ראי .env.example).")

    print("[INFO] לולאת הפקודות האינטראקטיבית תיושם בשלב 2c (feat/cli).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
