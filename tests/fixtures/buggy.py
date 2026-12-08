"""Sample module with a lint issue and a logic bug — the 'buggy' fixture.

- ``import math`` is unused (lint should flag it).
- ``average`` divides by ``len - 1``: wrong result and a ZeroDivisionError on a
  single-element list (logic bug the reviewer should catch).
"""

import math  # noqa: F401  (intentional unused import for the lint test)


def average(numbers):
    return sum(numbers) / (len(numbers) - 1)
