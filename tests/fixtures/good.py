"""Clean, correct sample module — the 'good' fixture for review tests."""


def sum_even(numbers: list[int]) -> int:
    """Return the sum of the even numbers in ``numbers``."""
    return sum(n for n in numbers if n % 2 == 0)


if __name__ == "__main__":
    print(sum_even([1, 2, 3, 4, 5, 6]))
