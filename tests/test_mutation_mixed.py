"""Regression for a Go report hiding changed production code in web/."""

import importlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

CI = Path(__file__).resolve().parents[1] / ".ci"
sys.path.insert(0, str(CI))
capture = importlib.import_module("mutation_capture").capture
evidence = importlib.import_module("mutation_evidence")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


def fixture(tmp_path, *, go=True, filename="price.ts", directory="."):
    repo = tmp_path / "pr"
    trusted = tmp_path / ".policy"
    for root in (trusted, repo):
        project = root / directory
        (project / "web/src").mkdir(parents=True)
        (project / "go.mod").write_text("module example.test/app\n")
        (project / "web/package.json").write_text("{}")
    git(repo, "init", "-q")
    git(repo, "config", "user.name", "Fixture")
    git(repo, "config", "user.email", "fixture@example.test")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD")
    if go:
        (repo / directory / "price.go").write_text("package price\n")
    (repo / directory / "web/src" / filename).write_text("export const price = 3;\n")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "change")
    head = git(repo, "rev-parse", "HEAD")
    return repo, trusted, base, head


def report(engine, base, head, total):
    return {
        "engine": {"name": engine, "ignored": 0}
        if engine == "stryker"
        else {"name": engine},
        "scope": {"base_sha": base, "head_sha": head, "no_targets": not total},
        "depth": "medium",
        "stats": {"total": total, "killed": total, "survived": 0},
    }


@pytest.mark.parametrize("go,directory", [(True, "."), (False, "services/app")])
def test_both_runners_and_proofs_are_required(tmp_path, go, directory):
    repo, trusted, base, head = fixture(tmp_path, go=go, directory=directory)
    steps = yaml.safe_load(
        (CI.parent / ".github/workflows/mutation-policy.yml").read_text()
    )["jobs"]["mutation-run"]["steps"]
    scripts = {
        step["id"]: step["run"] for step in steps if "id" in step and "run" in step
    }
    tools = tmp_path / ".workflow-ci/.ci"
    tools.parent.mkdir()
    shutil.copytree(CI, tools)
    output = tmp_path / "outputs"
    env = dict(
        os.environ,
        GITHUB_WORKSPACE=str(tmp_path),
        GITHUB_OUTPUT=str(output),
        RUNNER_TEMP=str(tmp_path),
        PROJECT_DIRECTORY=directory,
        SOURCE="workflow-ci-go",
        BASE_SHA=base,
        HEAD_SHA=head,
        DEPTH="medium",
        MUTATION_BASE_SHA=base,
        MUTATION_HEAD_SHA=head,
        MUTATION_WORKING_DIRECTORY=directory,
        MUTATION_POLICY_LABELS="",
        MUTATION_CHANGED_LINES_ONLY="true" if go else "false",
        MUTATION_DEPTH="medium",
        MUTATION_VENV="",
    )

    def run(step, cwd):
        script = scripts[step].replace(
            "uv run --no-project --python 3.12 python", sys.executable
        )
        script = script.replace(
            "${{ steps.runner.outputs.path }}", str(tools / "mutation-go.sh")
        )
        subprocess.run(["bash", "-c", script], env=env, cwd=cwd, check=True)

    run("budget", tmp_path)
    budget = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert budget["web-required"] == "true" and budget["scope-lines"] == "1"
    env.update(
        WEB_REQUIRED=budget["web-required"], MUTATION_TIME_BUDGET=budget["time-budget"]
    )
    for runner, engine, expected, total in [
        ("go", "gremlins", directory, int(go)),
        ("node", "stryker", str(Path(directory) / "web"), 3),
    ]:
        (tools / f"mutation-{runner}.sh").write_text(
            "set -eu\n"
            f'[[ "$MUTATION_WORKING_DIRECTORY" == "{expected}" ]]\n'
            '[[ -z "${GITHUB_OUTPUT:-}" ]]\n'
            + ('[[ "$MUTATION_MIXED_WEB" == true ]]\n' if runner == "node" else "")
            + "mkdir -p .quality\n"
            f"echo '{json.dumps(report(engine, base, head, total))}' > .quality/{engine}.json\n"
        )
    run("run-mutation", repo)
    run("evidence", tmp_path)
    raw = json.loads((tmp_path / "mutation-captured.json").read_text())
    result = evidence.validate(raw, "", repo, trusted, base, head, directory)
    assert result["stats"]["total"] == 3 + int(go)
    assert not result["scope"]["no_targets"]
    assert result["engines"]["stryker"]["killed"] == 3
    (repo / ".quality/stryker.json").unlink()
    with pytest.raises(ValueError, match="Stryker"):
        capture(repo, base, head, web=True)


def test_verifier_refuses_incomplete_or_stale_reports(tmp_path):
    repo, trusted, base, head = fixture(tmp_path)
    raw = report("gremlins", base, head, 2)

    def validate():
        evidence.validate(raw, "", repo, trusted, base, head)

    with pytest.raises(ValueError, match="Stryker"):
        validate()
    for web in (
        report("gremlins", base, head, 1),
        report("stryker", base, head, 0),
        report("stryker", base, "stale", 1),
        dict(report("stryker", base, head, 1), depth="high"),
        dict(
            report("stryker", base, head, 1),
            stats={"total": 1, "survived": 1, "killed": 0},
        ),
    ):
        raw["web"] = web
        with pytest.raises(ValueError):
            validate()
    raw["web"] = report("stryker", base, head, 1)
    raw["stats"].update(killed=1, survived=1)
    with pytest.raises(ValueError, match="surviving"):
        validate()
    (repo / "web/package.json").unlink()
    with pytest.raises(ValueError, match="web/package.json"):
        evidence.requires_web(repo, trusted, base, head)


def test_frontend_tests_only_do_not_trigger_stryker(tmp_path):
    repo, trusted, base, head = fixture(tmp_path, filename="price.spec.ts")
    result = evidence.validate(
        report("gremlins", base, head, 2), "", repo, trusted, base, head
    )
    assert "engines" not in result


def test_mixed_runner_rejects_ignored_even_with_one_kill(tmp_path):
    repo, trusted, base, head = fixture(tmp_path)
    raw = tmp_path / "report.json"
    output = tmp_path / "stryker.json"
    mutants = [{"status": "Killed"}, {"status": "Ignored"}]
    raw.write_text(json.dumps({"files": {"price.ts": {"mutants": mutants}}}))
    parser = (
        (CI / "mutation-node.sh").read_text().rsplit("<<'PY'\n", 1)[1].split("\nPY")[0]
    )
    command = [sys.executable, "-", raw, output, base, head, "medium", "0"]
    for mixed in ("false", "true"):
        completed = subprocess.run(
            command,
            input=parser,
            text=True,
            capture_output=True,
            env=dict(os.environ, MUTATION_MIXED_WEB=mixed),
        )
        web = json.loads(output.read_text())
        if mixed == "false":
            assert completed.returncode == 0
            assert web["stats"]["total"] == 1
        else:
            assert completed.returncode != 0
            assert web["stats"]["total"] == 2 and web["stats"]["other_bad"] == 1
            assert web["engine"]["ignored"] == 1
            web["stats"].update(total=1, other_bad=0)
        data = dict(report("gremlins", base, head, 1), web=web)
        with pytest.raises(ValueError, match="ignored"):
            evidence.validate(data, "", repo, trusted, base, head)
