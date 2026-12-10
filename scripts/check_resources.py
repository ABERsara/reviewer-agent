"""Check that every URL in agent.resources returns HTTP 200.

Run before committing a change to the curated link list (SPEC §5.1 requires every
learning-point link to be a live, official source):

    python scripts/check_resources.py

Exits non-zero and lists the offenders if any URL does not return 200.
"""

from __future__ import annotations

import sys
import urllib.request

# Make the repo root importable when run as a script.
sys.path.insert(0, __file__.rsplit("scripts", 1)[0].rstrip("/\\"))

from agent.resources import RESOURCES  # noqa: E402

_UA = "Mozilla/5.0 (reviewer-agent link check)"


def check_url(url: str, timeout: int = 25) -> int:
    req = urllib.request.Request(url, headers={"User-Agent": _UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - trusted allowlist
            return int(resp.status)
    except urllib.error.HTTPError as exc:  # type: ignore[attr-defined]
        return int(exc.code)
    except Exception:  # noqa: BLE001 - any network failure is a non-200 for this check
        return 0


def main() -> int:
    bad: list[tuple[str, str, int]] = []
    for topic, url in RESOURCES.items():
        code = check_url(url)
        mark = "OK " if code == 200 else "BAD"
        print(f"{mark} {code} {topic}: {url}")
        if code != 200:
            bad.append((topic, url, code))
    print(f"\nchecked {len(RESOURCES)} URLs, {len(bad)} not 200")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
