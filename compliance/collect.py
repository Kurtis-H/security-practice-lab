"""Collect evidence for each control in controls.toml from GitHub, and report.

    python compliance/collect.py --out evidence.json --md report.md
    python compliance/collect.py --threat-model threat-model.md

Read-only: it uses GitHub's public REST API (a token in GITHUB_TOKEN raises the
rate limit, nothing more). Every result carries the links it was judged on, so
an auditor can check the evidence without trusting this script. Standard
library only.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import sys
import tomllib
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

HERE = Path(__file__).parent
SHA = re.compile(r"^[0-9a-f]{40}$")


class Source(Protocol):
    def get(self, path: str) -> Any: ...


class GitHub:
    def __init__(self, token: str | None = None) -> None:
        self.token = token

    def get(self, path: str) -> Any:
        req = urllib.request.Request(
            "https://api.github.com" + path, headers={"Accept": "application/vnd.github+json"}
        )
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise


@dataclass
class Finding:
    control: str
    repo: str
    status: str  # pass, fail, manual
    detail: str
    evidence: list[str] = field(default_factory=list)


def _file(src: Source, repo: str, path: str) -> str | None:
    data = src.get(f"/repos/{repo}/contents/{path}")
    if not data or "content" not in data:
        return None
    return base64.b64decode(data["content"]).decode("utf-8", "replace")


def _workflows(src: Source, repo: str) -> dict[str, str]:
    listing = src.get(f"/repos/{repo}/contents/.github/workflows") or []
    out = {}
    for f in listing:
        if f["name"].endswith((".yml", ".yaml")):
            out[f["name"]] = _file(src, repo, f".github/workflows/{f['name']}") or ""
    return out


def _blob(repo: str, path: str) -> str:
    return f"https://github.com/{repo}/blob/main/{path}"


def check_merged_via_pr(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    commits = src.get(f"/repos/{repo}/commits?sha=main&per_page={spec.get('commits', 10)}") or []
    direct, links = [], []
    for c in commits:
        pulls = src.get(f"/repos/{repo}/commits/{c['sha']}/pulls") or []
        merged = [p for p in pulls if p.get("merged_at")]
        if merged:
            links.append(merged[0]["html_url"])
        else:
            direct.append(c["sha"][:7])
    if not commits:
        return Finding("", repo, "fail", "no commits found on main")
    if direct:
        return Finding(
            "",
            repo,
            "fail",
            f"{len(direct)} of {len(commits)} recent commits had no merged PR: {', '.join(direct)}",
            links,
        )
    return Finding(
        "",
        repo,
        "pass",
        f"the last {len(commits)} commits on main each came from a merged PR",
        links,
    )


def check_ci_green(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    wf = spec["workflow"]
    runs = (
        src.get(
            f"/repos/{repo}/actions/workflows/{wf}/runs?branch=main&status=completed&per_page=1"
        )
        or {}
    ).get("workflow_runs", [])
    if not runs:
        return Finding("", repo, "fail", f"no completed {wf} run on main")
    run = runs[0]
    ok = run["conclusion"] == "success"
    return Finding(
        "",
        repo,
        "pass" if ok else "fail",
        f"latest {wf} run on main: {run['conclusion']}",
        [run["html_url"]],
    )


def check_actions_pinned(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    loose = []
    for name, text in _workflows(src, repo).items():
        # `uses:` only as a step key: a line's own key, alone or after the
        # step's "- ". A key ending in "uses", such as `statuses: write`,
        # is not an action.
        for m in re.finditer(r"(?m)^\s*(?:-\s+)?uses:\s*([^\s#]+)", text):
            ref = m.group(1).strip("'\"")
            if ref.startswith(("./", "docker://")):
                continue
            if "@" not in ref or not SHA.match(ref.rsplit("@", 1)[1]):
                loose.append(f"{name}: {ref}")
    ev = [_blob(repo, ".github/workflows")]
    if loose:
        return Finding(
            "", repo, "fail", f"{len(loose)} unpinned: " + "; ".join(sorted(set(loose))[:6]), ev
        )
    return Finding("", repo, "pass", "every action is pinned to a commit SHA", ev)


def check_workflow_permissions(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    missing = [
        n for n, t in _workflows(src, repo).items() if not re.search(r"^permissions:", t, re.M)
    ]
    ev = [_blob(repo, ".github/workflows")]
    if missing:
        return Finding(
            "", repo, "fail", "no top-level permissions: " + ", ".join(sorted(missing)), ev
        )
    return Finding("", repo, "pass", "every workflow sets top-level permissions", ev)


def check_workflow_grep(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    for name, text in sorted(_workflows(src, repo).items()):
        for needle in spec["any"]:
            if needle in text:
                return Finding(
                    "",
                    repo,
                    "pass",
                    f"{name} runs {needle}",
                    [_blob(repo, f".github/workflows/{name}")],
                )
    return Finding("", repo, "fail", "no workflow runs any of: " + ", ".join(spec["any"]))


def check_test_exists(src: Source, repo: str, spec: dict[str, Any]) -> Finding:
    text = _file(src, repo, spec["path"])
    link = [_blob(repo, spec["path"])]
    if text is None:
        return Finding("", repo, "fail", f"{spec['path']} is missing")
    gone = [
        t
        for t in spec["tests"]
        if not re.search(rf"^\s*(async\s+)?def {re.escape(t)}\(", text, re.M)
    ]
    if gone:
        return Finding("", repo, "fail", f"{spec['path']} no longer has: " + ", ".join(gone), link)
    return Finding(
        "",
        repo,
        "pass",
        f"{len(spec['tests'])} test{'s' if len(spec['tests']) > 1 else ''} in {spec['path']}: "
        + ", ".join(spec["tests"]),
        link,
    )


CHECKS = {
    "merged_via_pr": check_merged_via_pr,
    "ci_green": check_ci_green,
    "actions_pinned": check_actions_pinned,
    "workflow_permissions": check_workflow_permissions,
    "workflow_grep": check_workflow_grep,
    "test_exists": check_test_exists,
}


def load(path: Path = HERE / "controls.toml") -> dict[str, Any]:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    ids = [c["id"] for c in data["control"]]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate control ids")
    for c in data["control"]:
        kind = c["check"]["kind"]
        if kind != "manual" and kind not in CHECKS:
            raise ValueError(f"{c['id']}: unknown check {kind!r}")
    for t in data.get("threat", []):
        unknown = set(t["controls"]) - set(ids)
        if unknown:
            raise ValueError(f"threat {t['id']}: unknown controls {sorted(unknown)}")
    return data


def collect(src: Source, data: dict[str, Any]) -> list[Finding]:
    findings = []
    for c in data["control"]:
        spec = c["check"]
        if spec["kind"] == "manual":
            findings.append(Finding(c["id"], "-", "manual", spec["note"]))
            continue
        repos = [spec["repo"]] if "repo" in spec else data["repos"]
        for repo in repos:
            f = CHECKS[spec["kind"]](src, repo, spec)
            f.control = c["id"]
            findings.append(f)
    return findings


def status_by_control(findings: list[Finding]) -> dict[str, str]:
    out: dict[str, str] = {}
    for f in findings:
        if f.status == "fail" or out.get(f.control) == "fail":
            out[f.control] = "fail"
        else:
            out.setdefault(f.control, f.status)
    return out


def report(data: dict[str, Any], findings: list[Finding], when: str) -> str:
    status = status_by_control(findings)
    n = {s: sum(v == s for v in status.values()) for s in ("pass", "fail", "manual")}
    lines = [
        "# Control evidence",
        "",
        f"Collected {when}. Pass: {n['pass']}. Fail: {n['fail']}. Needs a person: {n['manual']}.",
        "",
        "| Control | SOC 2 | NIST 800-53 | Status |",
        "|---|---|---|---|",
    ]
    for c in data["control"]:
        lines.append(
            f"| {c['id']} {c['title']} | {', '.join(c['soc2'])} | {', '.join(c['nist'])} | {status[c['id']]} |"
        )
    lines += ["", "## Evidence", ""]
    for f in findings:
        links = " ".join(f"[{i + 1}]({u})" for i, u in enumerate(f.evidence[:5]))
        lines.append(f"- **{f.control}** {f.repo}: {f.status}. {f.detail} {links}".rstrip())
    return "\n".join(lines) + "\n"


def threat_model(data: dict[str, Any]) -> str:
    controls = {c["id"]: c for c in data["control"]}
    lines = [
        "# Threat model: booking platform (STRIDE)",
        "",
        "Generated from controls.toml by `collect.py --threat-model`; edit that file, not this one.",
        "Each threat names the controls that answer it, and each control names the evidence collected for it.",
        "",
        "| Threat | Category | Controls | Evidence |",
        "|---|---|---|---|",
    ]
    for t in data["threat"]:
        ev = []
        for cid in t["controls"]:
            chk = controls[cid]["check"]
            if chk["kind"] == "test_exists":
                ev.append(f"[{chk['path'].rsplit('/', 1)[-1]}]({_blob(chk['repo'], chk['path'])})")
            elif chk["kind"] == "manual":
                ev.append("manual")
            else:
                ev.append(chk["kind"].replace("_", " "))
        cell = t["threat"] + (f" {t['note']}" if t.get("note") else "")
        ctl = ", ".join(f"{cid} {controls[cid]['title']}" for cid in t["controls"])
        lines.append(
            f"| {t['id']} {cell} | {t['stride']} | {ctl} | {', '.join(dict.fromkeys(ev))} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", help="evidence JSON")
    p.add_argument("--md", help="markdown report")
    p.add_argument("--threat-model", help="write the STRIDE table and exit")
    p.add_argument(
        "--fail-on-gap", action="store_true", help="exit 1 if any automated control fails"
    )
    args = p.parse_args(argv)
    data = load()
    if args.threat_model:
        Path(args.threat_model).write_text(threat_model(data), encoding="utf-8")
        return 0
    findings = collect(GitHub(os.getenv("GITHUB_TOKEN")), data)
    when = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    md = report(data, findings, when)
    if args.out:
        Path(args.out).write_text(
            json.dumps({"collected": when, "findings": [asdict(f) for f in findings]}, indent=2),
            encoding="utf-8",
        )
    if args.md:
        Path(args.md).write_text(md, encoding="utf-8")
    print(md)
    failed = any(v == "fail" for v in status_by_control(findings).values())
    return 1 if failed and args.fail_on_gap else 0


if __name__ == "__main__":
    sys.exit(main())
