"""Compute an arithmetic mean — contains an off-by-one / divide-by-zero bug."""


def average(numbers):
    # BUG: divides by len-1 -> wrong mean, and ZeroDivisionError on one element.
    return sum(numbers) / (len(numbers) - 1)
