"""A parser that swallows every exception (error-handling review case)."""


def parse_port(raw):
    try:
        return int(raw)
    except:  # noqa: E722  -- intentional bare except (review should flag it)
        # BUG: swallows all errors and hides the real cause; returns a magic default.
        return 8000
