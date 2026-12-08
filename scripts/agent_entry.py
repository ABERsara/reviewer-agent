"""PyInstaller entry point for the one-file ``agent.exe`` console build.

Kept tiny on purpose: it only delegates to ``agent.cli.main``. Build with::

    pyinstaller --onefile --console --name agent --paths . --clean --noconfirm \
        scripts/agent_entry.py

The resulting ``dist/agent.exe`` reads a ``.env`` placed next to it (see agent/cli.py).
"""

from __future__ import annotations

import sys

from agent.cli import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
