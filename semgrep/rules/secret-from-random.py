import random
import secrets
import string

# ruleid: secret-from-random
api_key = "".join(random.choices(string.ascii_letters, k=32))
# ruleid: secret-from-random
promo_code = f"SAVE-{random.randint(1000, 9999)}"


# ruleid: secret-from-random
def new_reset_token():
    return hex(random.getrandbits(128))


# ok: secret-from-random
api_key = secrets.token_urlsafe(32)
# ok: secret-from-random
promo_code = "SAVE-" + "".join(secrets.choice(string.digits) for _ in range(8))
# ok: secret-from-random
jitter = random.uniform(0.5, 1.5)
# ok: secret-from-random
sample_order = random.choice(["a", "b"])
