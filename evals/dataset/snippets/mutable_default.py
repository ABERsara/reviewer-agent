"""A function with a mutable default argument (classic Python pitfall case)."""


def add_item(item, basket=[]):
    # BUG: the default list is shared across calls and accumulates state.
    basket.append(item)
    return basket
