"""A helper with an unused import and no type hints (lint + style review case)."""

import math  # noqa: F401  -- intentional unused import (review/pyflakes should flag it)


def to_percent(part, whole):
    return part / whole * 100
