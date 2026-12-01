"""Check a Semgrep scan found exactly what it should: `python expect.py results.json RULE:FILE ...`.

Every expected finding must be there, and nothing else. A rule that stops finding
a planted bug fails this, and so does a new finding nobody has looked at.
"""

import json
import sys


def main(argv: list[str]) -> int:
    results = json.load(open(argv[1], encoding="utf-8"))
    found = sorted({(r["check_id"].rsplit(".", 1)[-1], r["path"]) for r in results["results"]})
    expected = sorted(tuple(e.split(":", 1)) for e in argv[2:])
    for rule, path in found:
        print(f"found     {rule}  {path}")
    missing = [e for e in expected if e not in found]
    extra = [f for f in found if f not in expected]
    for rule, path in missing:
        print(f"MISSING   {rule}  {path}  (a rule no longer catches it)")
    for rule, path in extra:
        print(f"UNEXPECTED {rule}  {path}  (fix it, or mark it with a reason)")
    if results.get("errors"):
        print("Semgrep errors:", results["errors"])
    return 1 if missing or extra or results.get("errors") else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
