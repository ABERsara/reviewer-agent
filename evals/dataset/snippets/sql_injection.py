"""A DB lookup that builds SQL with string formatting (security review case).

Adapted conceptually from a FastAPI practicum data-access layer. No real
database, credentials, or personal data — ``connection`` is an injected stub.
"""


def get_user_by_name(connection, name):
    # BUG: f-string interpolation into SQL enables SQL injection.
    query = f"SELECT * FROM users WHERE name = '{name}'"
    return connection.execute(query).fetchone()
