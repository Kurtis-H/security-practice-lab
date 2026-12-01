import sqlite3

from sqlalchemy import text

db = sqlite3.connect(":memory:")
q = input()

# ruleid: sql-built-from-strings
db.execute(f"SELECT id FROM products WHERE name LIKE '%{q}%'")
# ruleid: sql-built-from-strings
db.execute("SELECT id FROM users WHERE email = '%s'" % q)
# ruleid: sql-built-from-strings
db.execute("SELECT id FROM users WHERE email = '" + q + "'")
# ruleid: sql-built-from-strings
db.execute("SELECT id FROM users WHERE email = '{}'".format(q))
# ruleid: sql-built-from-strings
text(f"SELECT * FROM events WHERE id = {q}")

# Built first, run later (vuln-shop's VULN-01):
query = f"SELECT id, name FROM products WHERE hidden = 0 AND name LIKE '%{q}%'"
# ruleid: sql-built-from-strings
rows = db.execute(query).fetchall()

INDEX = "ix_seats"
# ok: sql-built-from-strings
db.execute(f"CREATE INDEX IF NOT EXISTS {INDEX} ON seats (event_id)")
# ok: sql-built-from-strings
db.execute("SELECT id FROM products WHERE name LIKE ?", (f"%{q}%",))
# ok: sql-built-from-strings
db.execute("SELECT id FROM products")
# ok: sql-built-from-strings
text("SELECT * FROM events WHERE id = :id")
# ok: sql-built-from-strings
print(f"searched for {q}")
