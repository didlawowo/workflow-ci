import py_compile
import re
import stat
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION_DIR = ROOT / ".github" / "actions" / "ruff-autofix"
ACTION = ACTION_DIR / "action.yml"
SCRIPT = ACTION_DIR / "autofix.sh"
COMMENT = ACTION_DIR / "comment.py"
DOC = ROOT / "docs" / "ruff-autofix.md"


def action():
    return yaml.safe_load(ACTION.read_text())


def git(repo, *args):
    return subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, check=True
    ).stdout.strip()


def make_repo(tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", "-q", str(remote)], check=True)
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "user.email", "test@example.test")
    git(repo, "config", "user.name", "Test")
    (repo / "app.py").write_text("import os\nx = 1\n")
    (repo / "uv.lock").write_text("# lock\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "remote", "add", "origin", str(remote))
    git(repo, "push", "-q", "origin", "HEAD:main")
    return repo, remote


def make_stub_bin(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    uv = bin_dir / "uvx"
    uv.write_text(
        '#!/usr/bin/env bash\nset -e\n[ -z "${TOKEN:-}${DEFAULT_TOKEN:-}" ] || exit 2\nwhile [ "$1" != ruff ]; do shift; done\nexec "$@"\n'
    )
    ruff = bin_dir / "ruff"
    ruff.write_text(
        """#!/usr/bin/env bash
set -u
case "${1:-}" in
  --version)
    [ "${STUB_MODE:-fix}" = missing ] && exit 1
    exit 0 ;;
  check)
    case "${STUB_MODE:-fix}" in
      fix) echo "# fix" >> app.py; exit 1 ;;
      lock) echo "# lock" >> uv.lock; exit 1 ;;
      fail) exit 2 ;;
      clean) exit 0 ;;
      formatfail) echo "# fix" >> app.py; exit 1 ;;
      tilde) printf "# ~~~\n" >> app.py; exit 1 ;;
      untracked) echo "cache" > cache.txt; exit 1 ;;
    esac ;;
  format)
    [ "${STUB_MODE:-fix}" = formatfail ] && exit 2
    exit 0 ;;
esac
exit 0
"""
    )
    for path in (uv, ruff):
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return bin_dir


def run_action(tmp_path, repo, bin_dir, **overrides):
    output = tmp_path / "output"
    output.write_text("")
    summary = tmp_path / "summary.md"
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "MODE": "patch",
        "TOKEN": "",
        "DEFAULT_TOKEN": "default-token",
        "COMMENT": "false",
        "PR_NUMBER": "42",
        "PR_HEAD_SHA": git(repo, "rev-parse", "HEAD"),
        "HEAD_REPO": "owner/repo",
        "BASE_REPO": "owner/repo",
        "HEAD_REF": "main",
        "ACTION_PATH": str(ACTION_DIR),
        "WORKING_DIRECTORY": str(repo),
        "RUNNER_TEMP": str(tmp_path),
        "GITHUB_RUN_ID": "1",
        "GITHUB_JOB": "test",
        "GITHUB_OUTPUT": str(output),
        "GITHUB_STEP_SUMMARY": str(summary),
        **overrides,
    }
    compute = {
        key: value
        for key, value in env.items()
        if key not in {"TOKEN", "DEFAULT_TOKEN"}
    }
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        env=dict(compute, PHASE="compute"),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0 and "changed=true" in output.read_text():
        result = subprocess.run(
            ["bash", str(SCRIPT)],
            env=dict(env, PHASE="publish"),
            capture_output=True,
            text=True,
            check=False,
        )
    return result, output.read_text(), summary.read_text() if summary.exists() else ""


def test_action_is_composite_opt_in_and_runs_the_script():
    data = action()
    assert data["runs"]["using"] == "composite"
    inputs = data["inputs"]
    assert inputs["mode"]["default"] == "patch"
    assert inputs["token"]["default"] == ""
    assert set(data["outputs"]) == {"changed", "patch-path"}
    step = next(s for s in data["runs"]["steps"] if s.get("id") == "autofix")
    assert step["run"] == 'bash "$ACTION_PATH/autofix.sh"'
    assert "PR_HEAD_SHA" in step["env"]
    assert "token" not in str(step).lower()
    assert "setup-python-env" not in ACTION.read_text()
    assert data["runs"]["steps"][-1]["env"]["PHASE"] == "publish"
    templates = list((ROOT / "templates").rglob("*.yml"))
    assert all("ruff-autofix" not in path.read_text() for path in templates)


def test_patch_mode_restores_the_tree_and_fails(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, output, summary = run_action(tmp_path, repo, make_stub_bin(tmp_path))
    assert result.returncode == 1, result.stderr
    assert "changed=true" in output
    assert git(repo, "status", "--porcelain") == ""
    assert "~~~diff" in summary


def test_patch_mode_succeeds_when_ruff_has_nothing_to_fix(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, output, _ = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="clean"
    )
    assert result.returncode == 0, result.stderr
    assert "changed=false" in output


def test_head_that_is_not_the_pull_request_head_is_refused(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, _ = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), PR_HEAD_SHA="0" * 40
    )
    assert result.returncode == 2
    assert "not the pull request head" in result.stderr
    assert git(repo, "status", "--porcelain") == ""


def test_unavailable_ruff_is_not_reported_as_no_fix(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, output, _ = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="missing"
    )
    assert result.returncode == 2
    assert "not runnable" in result.stderr
    assert "changed=false" not in output


def test_ruff_crash_is_an_error(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, _ = run_action(tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="fail")
    assert result.returncode == 2
    assert "failed to run" in result.stderr


def test_patch_touching_a_non_python_file_is_refused(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, _ = run_action(tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="lock")
    assert result.returncode == 2
    assert "unexpected files" in result.stderr
    assert git(repo, "status", "--porcelain") == ""


def test_commit_mode_guards(tmp_path):
    repo, _ = make_repo(tmp_path)
    head = git(repo, "rev-parse", "HEAD")
    cases = [
        ({"TOKEN": ""}, "bot/app token"),
        ({"TOKEN": "default-token"}, "bot/app token"),
        ({"TOKEN": "x", "DEFAULT_BRANCH": "main"}, "default branch"),
        ({"TOKEN": "x", "PR_HEAD_SHA": ""}, "head SHA"),
        ({"TOKEN": "x", "HEAD_REPO": "fork/repo"}, "fork"),
    ]
    for overrides, expected in cases:
        overrides = {"MODE": "commit", **overrides}
        result, _, _ = run_action(tmp_path, repo, make_stub_bin(tmp_path), **overrides)
        assert result.returncode == 2, result.stderr
        assert expected in result.stderr
    assert git(repo, "rev-parse", "HEAD") == head


def test_commit_mode_pushes_the_autofix(tmp_path):
    repo, remote = make_repo(tmp_path)
    result, _, _ = run_action(
        tmp_path,
        repo,
        make_stub_bin(tmp_path),
        MODE="commit",
        TOKEN="bot-token",
        PUSH_URL=f"file://{remote}",
    )
    assert result.returncode == 0, result.stderr
    assert (
        git(repo, "log", "-1", "--format=%s") == "chore(ruff): autofix [ruff-autofix]"
    )
    assert git(repo, "status", "--porcelain") == ""
    assert "autofix" in git(remote, "log", "-1", "--format=%s", "main")


def test_action_is_generic_and_does_not_name_a_consumer():
    text = ACTION.read_text() + SCRIPT.read_text()
    for consumer in (
        "ai-gateway",
        "ioniq",
        "keryx",
        "solar-monitoring",
        "moto-tracker",
    ):
        assert consumer not in text
    assert "[skip ci]" not in text.lower()


def test_comment_helper_only_touches_its_own_marker():
    py_compile.compile(COMMENT, doraise=True)
    text = COMMENT.read_text()
    assert 'MARKER = "<!-- ruff-autofix -->"' in text
    assert "/issues/{number}/comments" in text
    assert "/issues/comments/{comment_id}" in text
    assert "pulls/" not in text
    assert DOC.is_file()


def test_tree_is_restored_when_format_fails(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, _ = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="formatfail"
    )
    assert result.returncode == 2
    assert "format failed" in result.stderr
    assert git(repo, "status", "--porcelain") == ""


def test_marker_without_patch_succeeds(tmp_path):
    repo, _ = make_repo(tmp_path)
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: autofix [ruff-autofix]")
    before = git(repo, "rev-parse", "HEAD")
    result, output, _ = run_action(
        tmp_path,
        repo,
        make_stub_bin(tmp_path),
        MODE="commit",
        TOKEN="bot-token",
        STUB_MODE="clean",
    )
    assert result.returncode == 0, result.stderr
    assert "changed=false" in output
    assert git(repo, "rev-parse", "HEAD") == before


def test_marker_with_a_patch_is_refused(tmp_path):
    repo, remote = make_repo(tmp_path)
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: autofix [ruff-autofix]")
    before = git(repo, "rev-parse", "HEAD")
    result, _, _ = run_action(
        tmp_path,
        repo,
        make_stub_bin(tmp_path),
        MODE="commit",
        TOKEN="bot-token",
        PUSH_URL=f"file://{remote}",
    )
    assert result.returncode == 2
    assert "refusing to loop" in result.stderr
    assert git(repo, "rev-parse", "HEAD") == before
    assert git(repo, "status", "--porcelain") == ""


def test_fence_is_longer_than_tildes_in_the_patch(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, summary = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="tilde"
    )
    assert result.returncode == 1, result.stderr
    assert "~~~~~~diff" in summary
    assert "\n~~~~~~\n" in summary


def test_untracked_file_is_refused_and_removed(tmp_path):
    repo, _ = make_repo(tmp_path)
    result, _, _ = run_action(
        tmp_path, repo, make_stub_bin(tmp_path), STUB_MODE="untracked"
    )
    assert result.returncode == 2
    assert "unexpected files" in result.stderr
    assert not (repo / "cache.txt").exists()
    assert git(repo, "status", "--porcelain") == ""


def test_credential_helper_never_puts_the_token_in_the_url(tmp_path):
    script = SCRIPT.read_text()
    match = re.search(r"credential\.helper=([^']+)'", script)
    assert match, "credential helper not found"
    assert "https://x-access-token" not in script
    result = subprocess.run(
        ["git", "-c", f"credential.helper={match.group(1)}", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={
            "PATH": "/usr/bin:/bin",
            "HOME": str(tmp_path),
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_SYSTEM": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "TOKEN": "secret-token",
        },
        check=False,
    )
    assert "password=secret-token" in result.stdout
    assert "username=x-access-token" in result.stdout
