"""Prove the Nuclei templates: each must match vuln-shop's vulnerable build, none its secure one.

A template that never matches finds nothing; one that matches the fixed build
would raise false alarms in every scan after the fix. Run both builds first:

    VULN_MODE=vulnerable uvicorn app.run:app --port 8302
    VULN_MODE=secure uvicorn app.run:app --port 8301
    python nuclei/expect.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATES = HERE / "templates"
VULNERABLE = os.environ.get("VULNERABLE_URL", "http://127.0.0.1:8302")
SECURE = os.environ.get("SECURE_URL", "http://127.0.0.1:8301")


def matched(target: str, out: Path) -> set[str]:
    subprocess.run(
        [
            "nuclei",
            "-t",
            str(TEMPLATES),
            "-u",
            target,
            "-jsonl",
            "-o",
            str(out),
            "-duc",
            "-ni",
            "-silent",
            "-timeout",
            "10",
        ],
        check=True,
    )
    lines = out.read_text().splitlines() if out.exists() else []
    return {json.loads(line)["template-id"] for line in lines if line.strip()}


def main() -> int:
    templates = {p.stem for p in TEMPLATES.glob("*.yaml")}
    out = HERE.parent / "results"
    out.mkdir(exist_ok=True)
    on_vulnerable = matched(VULNERABLE, out / "nuclei-vulnerable.jsonl")
    on_secure = matched(SECURE, out / "nuclei-secure.jsonl")
    ok = True
    print("| Template | Vulnerable build | Secure build |")
    print("|---|---|---|")
    for t in sorted(templates):
        hit_v, hit_s = t in on_vulnerable, t in on_secure
        ok &= hit_v and not hit_s
        print(
            f"| {t} | {'found' if hit_v else '**missed**'} | {'**false alarm**' if hit_s else 'clean'} |"
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
