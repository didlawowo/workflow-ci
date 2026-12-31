"""Behavioral regression for #75; only local Git repos, no GitHub credentials."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = (
    Path(__file__).resolve().parents[1] / ".github/actions/checkout-source/checkout.sh"
)


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def source(tmp_path):
    repo = tmp_path / "server" / "owner" / "repo.git"
    repo.mkdir(parents=True)
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "CI")
    git(repo, "config", "user.email", "ci@example.invalid")
    (repo / "app.py").write_text("value = 1\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{base},.workflow-ci")
    (repo / "app.py").write_text("value = 2\n")
    git(repo, "add", "app.py")
    git(repo, "commit", "-qm", "orphan gitlink and change")
    return repo, base, git(repo, "rev-parse", "HEAD")


def checkout(tmp_path, sha, **overrides):
    env = {
        **os.environ,
        "GITHUB_WORKSPACE": str(tmp_path / "workspace"),
        "RUNNER_TEMP": str(tmp_path / "runner-temp"),
        "GITHUB_SERVER_URL": (tmp_path / "server").as_uri(),
        "CHECKOUT_REPOSITORY": "owner/repo",
        "CHECKOUT_REF": sha,
        "CHECKOUT_TOKEN": "secret-test-token",
        "GITHUB_OUTPUT": str(tmp_path / "output"),
    }
    env.update(overrides)
    return subprocess.run(
        ["bash", str(SCRIPT)], env=env, capture_output=True, text=True, timeout=20
    )


def test_orphan_gitlink_full_history_clean_reuse_and_no_credentials(tmp_path):
    _, base, head = source(tmp_path)
    result = checkout(tmp_path, head)
    assert result.returncode == 0, result.stderr
    workspace = tmp_path / "workspace"
    assert git(workspace, "rev-parse", "HEAD") == head
    assert git(workspace, "rev-parse", f"{base}^{{commit}}") == base
    assert ".workflow-ci" in git(workspace, "ls-files", "--stage")
    assert not (workspace / ".gitmodules").exists()
    assert (workspace / "app.py").read_text() == "value = 2\n"
    assert "without submodule traversal" in result.stdout
    assert "secret-test-token" not in (workspace / ".git/config").read_text()
    assert "extraheader" not in (workspace / ".git/config").read_text()
    assert not list((tmp_path / "runner-temp").iterdir())
    (workspace / "stale").write_text("remove me")
    result = checkout(tmp_path, base)
    assert result.returncode == 0, result.stderr
    assert not (workspace / "stale").exists()
    assert (workspace / "app.py").read_text() == "value = 1\n"


def test_bad_ref_and_failed_fetch_do_not_destroy_workspace(tmp_path):
    source(tmp_path)
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "keep").write_text("safe")
    for ref in ("main", "a" * 40, "x; echo dangerous"):
        result = checkout(tmp_path, ref)
        assert result.returncode != 0
        assert (workspace / "keep").read_text() == "safe"


@pytest.mark.parametrize(
    "option,value",
    [("CHECKOUT_PERSIST_CREDENTIALS", "true"), ("CHECKOUT_FETCH_DEPTH", "1")],
)
def test_security_contract_cannot_be_weakened(tmp_path, option, value):
    _, _, head = source(tmp_path)
    result = checkout(tmp_path, head, **{option: value})
    assert result.returncode != 0


def test_prospective_merge_is_checked_out_not_replaced_with_pr_head(tmp_path):
    repo, base, head = source(tmp_path)
    git(repo, "checkout", "-qb", "other", base)
    (repo / "base-change").write_text("also included")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base advanced")
    git(repo, "merge", "--no-ff", "-m", "merge", head)
    merge = git(repo, "rev-parse", "HEAD")
    result = checkout(tmp_path, merge)
    assert result.returncode == 0, result.stderr
    assert git(tmp_path / "workspace", "rev-parse", "HEAD") == merge
    assert (tmp_path / "workspace/base-change").exists()


def test_checkout_retains_other_branch_commits_for_trusted_event_diffs(tmp_path):
    repo, base, head = source(tmp_path)
    git(repo, "checkout", "-qb", "event-base", base)
    (repo / "event-base.txt").write_text("base event commit\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "event base")
    event_base = git(repo, "rev-parse", "HEAD")

    git(repo, "checkout", "-q", "--detach", head)
    result = checkout(
        tmp_path, head, CHECKOUT_BASE_REF=event_base, CHECKOUT_HEAD_REF=head
    )
    assert result.returncode == 0, result.stderr
    workspace = tmp_path / "workspace"
    assert git(workspace, "rev-parse", f"{event_base}^{{commit}}") == event_base
    assert git(workspace, "rev-parse", f"{head}^{{commit}}") == head


def test_policy_integrity_checkouts_preserve_trusted_tree_with_orphans_on_both_sides(
    tmp_path,
):
    import yaml

    repo, _, base = source(tmp_path)
    (repo / "app.py").write_text("value = 3\n")
    git(repo, "add", "app.py")
    git(repo, "commit", "-qm", "candidate also retains orphan")
    head = git(repo, "rev-parse", "HEAD")
    workspace = tmp_path / "workspace"
    trusted = workspace / ".workflow-ci-policy"
    helper = trusted / ".github/actions/checkout-source/checkout.sh"
    helper.parent.mkdir(parents=True)
    helper.write_bytes(SCRIPT.read_bytes())
    (trusted / "keep").write_text("protected implementation")
    workflow = yaml.safe_load(
        (SCRIPT.parents[2] / "workflows/policy-integrity.yml").read_text()
    )
    steps = workflow["jobs"]["policy-integrity"]["steps"]
    verification = next(
        i
        for i, step in enumerate(steps)
        if step.get("name")
        == "Load trusted workflow-ci policy without network access"
    )
    assert verification < next(
        i
        for i, step in enumerate(steps)
        if step.get("name") == "Checkout protected base"
    )
    for name, sha, target in [
        ("Checkout protected base", base, ".policy-base"),
        (
            "Checkout untrusted candidate without executing it",
            head,
            ".policy-candidate",
        ),
    ]:
        step = next(step for step in steps if step.get("name") == name)
        env = {
            **os.environ,
            "GITHUB_WORKSPACE": str(workspace),
            "RUNNER_TEMP": str(tmp_path / "runner-temp"),
            "GITHUB_SERVER_URL": (tmp_path / "server").as_uri(),
            "CHECKOUT_REPOSITORY": "owner/repo",
            "CHECKOUT_REF": sha,
            "CHECKOUT_TOKEN": "sentinel-credential",
            "CHECKOUT_BASE_REF": "",
            "CHECKOUT_HEAD_REF": "",
        }
        completed = subprocess.run(
            ["bash", "-euo", "pipefail", "-c", step["run"]],
            cwd=workspace,
            env=env,
            capture_output=True,
            text=True,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert git(workspace / target, "rev-parse", "HEAD") == sha
        assert "160000 " in git(workspace / target, "ls-files", "--stage")
        assert (
            "sentinel-credential"
            not in (workspace / target / ".git/config").read_text()
        )
        assert (trusted / "keep").read_text() == "protected implementation"
    assert (workspace / ".policy-base/app.py").read_text() == "value = 2\n"
    assert (workspace / ".policy-candidate/app.py").read_text() == "value = 3\n"


@pytest.mark.parametrize(
    "failure,interruptions,expected",
    [
        ("RPC failed; curl 92 HTTP/2 stream", 1, [0, 15, 0]),
        ("fetch-pack: unexpected disconnect", 2, [0, 15, 0, 60, 0]),
        ("fatal: early EOF", 3, [0, 15, 0, 60, 0]),
        ("RPC failed; HTTP 403 curl 22", 1, [0]),
        ("fatal: Authentication failed", 1, [0]),
        ("fatal: not our ref", 1, [0]),
    ],
)
def test_retry_only_interrupted_fetch(tmp_path, failure, interruptions, expected):
    _, base, head = source(tmp_path)
    tools = tmp_path / "bin"
    tools.mkdir()
    log = tmp_path / "events"
    log.touch()
    for name, body in {
        "sleep": 'echo "$1" >> "$EVENTS"',
        "git": """
if [[ " $* " == *" fetch "* ]]; then
    echo 0 >> "$EVENTS"
    if (( $(grep -c '^0$' "$EVENTS") <= INTERRUPTIONS )); then
        echo "$FAILURE $CHECKOUT_TOKEN" >&2
        exit 128
    fi
fi
exec "$REAL_GIT" "$@"
""",
    }.items():
        tool = tools / name
        tool.write_text("#!/usr/bin/env bash\n" + body)
        tool.chmod(0o700)
    result = checkout(
        tmp_path,
        head,
        PATH=f"{tools}:{os.environ['PATH']}",
        REAL_GIT=subprocess.check_output(["which", "git"], text=True).strip(),
        EVENTS=str(log),
        FAILURE=failure,
        INTERRUPTIONS=str(interruptions),
        CHECKOUT_BASE_REF=base,
    )
    assert list(map(int, log.read_text().splitlines())) == expected
    assert "secret-test-token" not in result.stderr + result.stdout
    if expected.count(0) > interruptions:
        assert result.returncode == 0
        assert git(tmp_path / "workspace", "rev-parse", "HEAD") == head
    else:
        assert result.returncode == 128
        assert not (tmp_path / "workspace/.git").exists()
        if interruptions == 3:
            assert "checkout-source: fetch interrupted" in result.stdout
