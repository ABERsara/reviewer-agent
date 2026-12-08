"""A service function that assumes the lookup always succeeds (robustness case).

Adapted conceptually from a FastAPI practicum service layer. ``repo`` is an
injected repository stub; no network, DB, or personal data here.
"""


def get_display_name(repo, user_id):
    # BUG: repo.find() may return None -> AttributeError; no not-found handling.
    user = repo.find(user_id)
    return user.first_name + " " + user.last_name
