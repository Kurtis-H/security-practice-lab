import hmac


def check(given_key, stored_key, token, signature, expected, row, password, email, session):
    # ruleid: secret-compared-with-equals
    if given_key == stored_key:
        return True
    # ruleid: secret-compared-with-equals
    if signature != expected:
        return False
    # ok: secret-compared-with-equals
    if hmac.compare_digest(given_key, stored_key):
        return True
    # ok: secret-compared-with-equals
    if token is None or token == "":
        return False
    # ruleid: secret-compared-with-equals
    if hash_password(given_key, "salt") == row["password_hash"]:
        return True
    # ok: secret-compared-with-equals
    if password.strip().lower() == email:
        return False
    # ok: secret-compared-with-equals
    found = session.scalar(select(User).where(User.api_key_hash == hash_key(given_key)))
    return False
