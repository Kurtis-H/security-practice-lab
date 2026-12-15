"""The evidence collector against a fake GitHub: each check passes on good
evidence and fails, saying why, on the specific gap it exists to catch."""

import base64
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import collect  # noqa: E402

REPO = "o/r"
GOOD_CI = """name: CI
permissions:
  contents: read
jobs:
  t:
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
      - uses: ./local-action
      - run: pip-audit
"""


class FakeGitHub:
    def __init__(self, files=None, commits=None, pulls=None, runs=None):
        self.files = files if files is not None else {".github/workflows/ci.yml": GOOD_CI}
        self.commits = commits if commits is not None else ["a" * 40, "b" * 40]
        self.pulls = (
            pulls
            if pulls is not None
            else {c: [{"merged_at": "x", "html_url": f"pr/{c[:1]}"}] for c in self.commits}
        )
        self.runs = runs if runs is not None else [{"conclusion": "success", "html_url": "run/1"}]

    def get(self, path):
        prefix = f"/repos/{REPO}/"
        assert path.startswith(prefix)
        rest = path[len(prefix) :]
        if rest == "contents/.github/workflows":
            return [
                {"name": p.rsplit("/", 1)[1]}
                for p in self.files
                if p.startswith(".github/workflows/")
            ]
        if rest.startswith("contents/"):
            text = self.files.get(rest[len("contents/") :])
            return None if text is None else {"content": base64.b64encode(text.encode()).decode()}
        if rest.startswith("commits?"):
            return [{"sha": s} for s in self.commits]
        if rest.startswith("commits/") and rest.endswith("/pulls"):
            return self.pulls.get(rest.split("/")[1], [])
        if rest.startswith("actions/workflows/"):
            return {"workflow_runs": self.runs}
        raise AssertionError(path)


def run(kind, src, **spec):
    return collect.CHECKS[kind](src, REPO, {"kind": kind, **spec})


def test_good_evidence_passes_every_automated_check():
    src = FakeGitHub(
        files={".github/workflows/ci.yml": GOOD_CI, "tests/test_x.py": "def test_a():\n    pass\n"}
    )
    assert run("merged_via_pr", src, commits=2).status == "pass"
    assert run("ci_green", src, workflow="ci.yml").status == "pass"
    assert run("actions_pinned", src).status == "pass"
    assert run("workflow_permissions", src).status == "pass"
    assert (
        run("workflow_grep", src, any=["osv-scanner", "pip-audit"]).detail
        == "ci.yml runs pip-audit"
    )
    assert run("test_exists", src, path="tests/test_x.py", tests=["test_a"]).status == "pass"


def test_a_commit_pushed_straight_to_main_fails_change_management():
    src = FakeGitHub(
        commits=["a" * 40, "c" * 40], pulls={"a" * 40: [{"merged_at": "x", "html_url": "pr/1"}]}
    )
    f = run("merged_via_pr", src, commits=2)
    assert f.status == "fail" and "1 of 2 recent commits had no merged PR: ccccccc" in f.detail


def test_a_closed_unmerged_pr_does_not_count():
    src = FakeGitHub(
        commits=["a" * 40], pulls={"a" * 40: [{"merged_at": None, "html_url": "pr/9"}]}
    )
    assert run("merged_via_pr", src).status == "fail"


def test_red_or_missing_ci_fails():
    assert (
        run(
            "ci_green",
            FakeGitHub(runs=[{"conclusion": "failure", "html_url": "r"}]),
            workflow="ci.yml",
        ).status
        == "fail"
    )
    assert (
        run("ci_green", FakeGitHub(runs=[]), workflow="ci.yml").detail
        == "no completed ci.yml run on main"
    )


@pytest.mark.parametrize(
    "uses",
    [
        "actions/checkout@v7",
        "actions/checkout@main",
        "actions/checkout",
        "actions/checkout@3d3c42e",
    ],
)
def test_an_action_on_a_tag_branch_or_short_sha_fails_pinning(uses):
    f = run(
        "actions_pinned",
        FakeGitHub(files={".github/workflows/ci.yml": GOOD_CI + f"      - uses: {uses}\n"}),
    )
    assert f.status == "fail" and uses in f.detail


def test_a_permission_named_statuses_is_not_an_action():
    perms = GOOD_CI.replace("  contents: read\n", "  contents: read\n  statuses: write\n")
    f = run("actions_pinned", FakeGitHub(files={".github/workflows/ci.yml": perms}))
    assert f.status == "pass", f.detail


def test_a_quoted_or_unindented_step_key_is_still_checked():
    for line in ["      - uses: 'actions/checkout@v7'\n", "        uses: actions/cache@v4\n"]:
        f = run("actions_pinned", FakeGitHub(files={".github/workflows/ci.yml": GOOD_CI + line}))
        assert f.status == "fail", line


def test_a_workflow_without_top_level_permissions_fails():
    files = {
        ".github/workflows/ci.yml": GOOD_CI,
        ".github/workflows/x.yml": "jobs:\n  t:\n    permissions: write-all\n",
    }
    f = run("workflow_permissions", FakeGitHub(files=files))
    assert f.status == "fail" and f.detail == "no top-level permissions: x.yml"


def test_no_scanner_fails():
    f = run(
        "workflow_grep",
        FakeGitHub(files={".github/workflows/ci.yml": "permissions: {}\n"}),
        any=["osv-scanner"],
    )
    assert f.status == "fail"


def test_a_deleted_or_renamed_test_fails_its_control():
    src = FakeGitHub(
        files={"tests/test_x.py": "def test_a():\n    pass\n# def test_b(): commented out\n"}
    )
    f = run("test_exists", src, path="tests/test_x.py", tests=["test_a", "test_b"])
    assert f.status == "fail" and f.detail.endswith("no longer has: test_b")
    assert (
        run("test_exists", src, path="tests/gone.py", tests=["test_a"]).detail
        == "tests/gone.py is missing"
    )


def test_one_failing_repo_fails_the_control():
    findings = [
        collect.Finding("C", "a", "pass", ""),
        collect.Finding("C", "b", "fail", ""),
        collect.Finding("M", "-", "manual", ""),
    ]
    assert collect.status_by_control(findings) == {"C": "fail", "M": "manual"}


def test_the_catalog_is_complete():
    data = collect.load()
    for c in data["control"]:
        assert c["soc2"] and c["nist"], c["id"]
    covered = {cid for t in data["threat"] for cid in t["controls"]}
    assert covered == {c["id"] for c in data["control"]}, (
        "every control answers at least one threat"
    )
    assert {t["stride"] for t in data["threat"]} == {
        "Spoofing",
        "Tampering",
        "Repudiation",
        "Information disclosure",
        "Denial of service",
        "Elevation of privilege",
    }


def test_a_threat_naming_an_unknown_control_is_refused(tmp_path):
    bad = tmp_path / "c.toml"
    bad.write_text(
        'repos = []\n[[control]]\nid = "A"\ntitle = "t"\nsoc2 = ["x"]\nnist = ["y"]\ncheck = { kind = "manual", note = "n" }\n'
        '[[threat]]\nid = "T"\nstride = "Spoofing"\nthreat = "t"\ncontrols = ["B"]\n'
    )
    with pytest.raises(ValueError, match="unknown controls"):
        collect.load(bad)


def test_the_committed_threat_model_is_up_to_date():
    assert (Path(collect.HERE) / "threat-model.md").read_text() == collect.threat_model(
        collect.load()
    )


def test_report_counts_and_links():
    data = collect.load()
    findings = collect.collect(
        FakeGitHub(),
        {"repos": [REPO], "control": [c for c in data["control"] if c["id"] in ("CFG-1", "VUL-3")]},
    )
    md = collect.report(
        {"control": [c for c in data["control"] if c["id"] in ("CFG-1", "VUL-3")]}, findings, "now"
    )
    assert "Pass: 1. Fail: 0. Needs a person: 1." in md
    assert "[1](https://github.com/o/r/blob/main/.github/workflows)" in md
