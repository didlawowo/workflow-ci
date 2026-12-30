"""Publication workflow and reporter CLI contracts for issues 79 and 80."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    "quality_result,mutation_result,required,report_file,report_present,independent,success",
    [
        ("success", "success", "false", "", "false", "true", True),
        ("success", "success", "true", "scoped-mutation.json", "true", "true", True),
        ("failure", "success", "false", "", "false", "true", False),
        ("success", "failure", "false", "", "false", "true", False),
        ("success", "success", "true", "", "true", "true", False),
        ("success", "success", "true", "scoped-mutation.json", "false", "true", False),
        ("success", "success", "", "", "false", "true", False),
        # Independent verification disabled: the quality job must have skipped.
        ("skipped", "success", "false", "", "false", "false", True),
        ("success", "success", "false", "", "false", "false", False),
    ],
)
def test_trusted_gate_is_independent_from_publication(
    quality_result,
    mutation_result,
    required,
    report_file,
    report_present,
    independent,
    success,
):
    data = yaml.safe_load((ROOT / ".github/workflows/quality-evidence.yml").read_text())
    steps = data["jobs"]["trusted-gate"]["steps"]
    gate = next(
        s for s in steps if s.get("name") == "Enforce trusted execution verdict"
    )
    completed = subprocess.run(
        ["bash", "-c", gate["run"]],
        env={
            **os.environ,
            "PROJECT_TYPE": "go",
            "QUALITY_STATUS": "true",
            "TEST_STATUS": "success",
            "DOCS_ONLY": "false",
            "SECURITY_ISSUES": "0",
            "PROJECT_ERRORS": "0",
            "SONAR_REQUIRED": "false",
            "QUALITY_RESULT": quality_result,
            "INDEPENDENT_ENABLED": independent,
            "SCOPE_RESULT": "skipped",
            "SCOPE_REQUESTED": "false",
            "MUTATION_RESULT": mutation_result,
            "MUTATION_REQUIRED": required,
            "MUTATION_REPORT_FILE": report_file,
            "MUTATION_REPORT_PRESENT": report_present,
            "GITHUB_OUTPUT": os.devnull,
        },
        check=False,
        capture_output=True,
    )
    assert (completed.returncode == 0) is success


def test_workflow_propagates_result_independently_and_publishes_missing_artifacts():
    data = yaml.safe_load((ROOT / ".github/workflows/quality-evidence.yml").read_text())
    steps = data["jobs"]["publish-evidence"]["steps"]
    materialize = next(s for s in steps if s.get("id") == "mutation-evidence-inline")
    publisher = next(
        s for s in steps if s.get("name") == "Publish trusted quality evidence"
    )
    assert materialize["if"] == "needs.mutation.outputs.required == 'true'"
    assert "REPORT_B64" not in materialize.get("env", {})
    assert "${{ needs.mutation.outputs.report-b64 }}" in materialize["run"]
    assert "B64_REPORT" in materialize["run"]
    assert materialize["continue-on-error"] is True
    assert publisher["if"] == "always()"
    assert publisher["continue-on-error"] is True
    assert (
        publisher["with"]["mutation-result"]
        == "${{ !inputs.mutation-blocking && 'informative' || needs.mutation.result || 'unknown' }}"
    )
    assert (
        publisher["with"]["mutation-required"]
        == "${{ !inputs.mutation-blocking && 'false' || needs.mutation.outputs.required || 'unknown' }}"
    )
    assert data["jobs"]["independent-verification"]["permissions"] == {
        "contents": "read",
        "actions": "read",
    }


def test_mutation_policy_does_not_inject_large_base64_outputs_into_environment():
    data = yaml.safe_load((ROOT / ".github/workflows/mutation-policy.yml").read_text())
    steps = data["jobs"]["mutation-verify"]["steps"]
    materialize = next(
        s
        for s in steps
        if s.get("name") == "Materialize mutation evidence from job outputs"
    )
    env = materialize.get("env", {})
    assert "EVIDENCE_B64" not in env
    assert "RESULTS_B64" not in env
    assert "${{ toJSON(needs.mutation-run.outputs) }}" in materialize["run"]
    assert "mutation_capture.py decode" in materialize["run"]
    assert "JSON_MUTATION_OUTPUTS" in materialize["run"]


@pytest.mark.parametrize(
    "extra,expected,detail",
    [
        (
            ["--mutation-result", "failure", "--mutation-required", "unknown"],
            "FAIL",
            "execution: failure",
        ),
        (
            ["--mutation-result", "success", "--mutation-required", "false"],
            "PASS",
            "execution: success",
        ),
        (["--security-scan-errors", "1"], "FAIL", "1 scanner execution error(s)"),
    ],
)
def test_cli_json_and_markdown_agree(tmp_path, extra, expected, detail):
    output = tmp_path / "result.json"
    markdown = tmp_path / "result.md"
    args = [
        sys.executable,
        str(ROOT / "quality_report.py"),
        "--tests-total",
        "10",
        "--tests-failed",
        "0",
        "--test-status",
        "success",
        "--coverage-percentage",
        "94.7",
        "--quality-status",
        "true",
        "--security-issues",
        "0",
        "--output-json",
        str(output),
        "--output-markdown",
        str(markdown),
        *extra,
    ]
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "QUALITY_"))
    }
    completed = subprocess.run(
        args, cwd=tmp_path, env=env, check=False, capture_output=True, text=True
    )
    assert completed.returncode == 0, completed.stderr
    value = json.loads(output.read_text())
    assert value["gate"]["status"] == expected
    assert f"**{expected}**" in markdown.read_text()
    assert detail in markdown.read_text()
    if "--security-scan-errors" in extra:
        assert value["security"]["issues"] == 0
        assert value["security"]["scan_errors"] == 1


@pytest.mark.parametrize(
    "workflow",
    [
        ROOT / ".github/workflows/mutation-policy.yml",
        ROOT / "templates/forgejo/mutation-policy.yml",
    ],
)
def test_scoped_mutation_validator_imports_configparser(workflow):
    text = workflow.read_text()
    marker = "Validate mutation evidence for changed Python functions"
    scoped = text.split(marker, 1)[1]
    if workflow.name == "mutation-policy.yml" and workflow.parent.name == "workflows":
        assert ".ci/mutation_evidence.py" in scoped
        assert '--trusted "$GITHUB_WORKSPACE/.policy"' in scoped
    else:
        validator = scoped.split("PY", 1)[1]
        assert "import configparser" in validator


@pytest.mark.parametrize(
    "workflow",
    [
        ROOT / ".github/workflows/mutation-policy.yml",
        ROOT / "templates/forgejo/mutation-policy.yml",
    ],
)
def test_capture_preserves_trusted_runner_mutation_diagnostics(workflow):
    text = workflow.read_text()
    marker = "Capture mutmut diagnostics"
    capture = text.split(marker, 1)[1].split("- name:", 1)[0]
    assert "[[ -s .quality/mutmut-results.txt ]]" in capture
    assert "Preserving mutation diagnostics produced by the trusted runner" in capture


@pytest.mark.parametrize(
    "scope_requested,scope_result,success",
    [
        ("true", "success", True),
        ("true", "failure", False),
        ("true", "cancelled", False),
        ("true", "skipped", False),
        ("false", "skipped", True),
        ("false", "success", False),
    ],
)
def test_trusted_gate_enforces_the_change_scope(scope_requested, scope_result, success):
    data = yaml.safe_load((ROOT / ".github/workflows/quality-evidence.yml").read_text())
    gate = next(
        s
        for s in data["jobs"]["trusted-gate"]["steps"]
        if s.get("name") == "Enforce trusted execution verdict"
    )
    completed = subprocess.run(
        ["bash", "-c", gate["run"]],
        env={
            **os.environ,
            "PROJECT_TYPE": "go",
            "QUALITY_STATUS": "true",
            "TEST_STATUS": "success",
            "DOCS_ONLY": "false",
            "SECURITY_ISSUES": "0",
            "PROJECT_ERRORS": "0",
            "SONAR_REQUIRED": "false",
            "QUALITY_RESULT": "success",
            "INDEPENDENT_ENABLED": "true",
            "SCOPE_RESULT": scope_result,
            "SCOPE_REQUESTED": scope_requested,
            "MUTATION_RESULT": "success",
            "MUTATION_REQUIRED": "false",
            "MUTATION_REPORT_FILE": "",
            "MUTATION_REPORT_PRESENT": "false",
            "GITHUB_OUTPUT": os.devnull,
        },
        check=False,
        capture_output=True,
    )
    assert (completed.returncode == 0) is success


def test_scans_and_verdict_never_share_the_test_job():
    jobs = yaml.safe_load(
        (ROOT / ".github/workflows/quality-evidence.yml").read_text()
    )["jobs"]
    scans = jobs["python-scans"]
    assert scans["permissions"] == {"contents": "read"}
    assert scans["needs"] == ["change-scope"]
    assert [step["uses"] for step in scans["steps"]] == [
        "$/.github/actions/setup-uv",
        "$/.github/actions/checkout-source",
        "$/.github/actions/isolated-python-scans",
    ]
    assert "python-scans" in jobs["trusted-gate"]["needs"]
    gate = jobs["trusted-gate"]["steps"][0]
    assert gate["env"]["SCANS_RESULT"] == "${{ needs.python-scans.result }}"
    assert gate["env"]["SCAN_ISSUES"] == "${{ needs.python-scans.outputs.issues }}"
    assert "env." not in str(gate["env"])
    action = ROOT / ".github/actions/python-quality-security/action.yml"
    upload = yaml.safe_load(action.read_text())["runs"]["steps"][-1]
    assert "inputs.run-bandit == 'true' && format(" in upload["with"]["path"]


@pytest.mark.parametrize(
    "change",
    [
        {},
        {"SCANS_RESULT": "failure"},
        {"SCANS_RESULT": "skipped"},
        {"SCAN_ERRORS": ""},
        {"SCAN_ISSUES": "1"},
        {"TEST_STATUS": "failure"},
        {"QUALITY_STATUS": "false"},
        {"SONAR_REQUIRED": "true", "SONAR_STATUS": "failure"},
        {"SECURITY_ISSUES": "bad"},
        {"SCANS_RESULT": "cancelled"},
    ],
)
def test_isolated_scan_gate_fails_closed(tmp_path, change):
    jobs = yaml.safe_load(
        (ROOT / ".github/workflows/quality-evidence.yml").read_text()
    )["jobs"]
    output = tmp_path / "out"
    env = dict(
        PATH=os.environ["PATH"],
        PROJECT_TYPE="python",
        QUALITY_STATUS="true",
        DOCS_ONLY="false",
        TEST_STATUS="success",
        SONAR_REQUIRED="false",
        SECURITY_ISSUES="0",
        PROJECT_ERRORS="0",
        SCAN_ISSUES="0",
        SCAN_ERRORS="0",
        SCANS_RESULT="success",
        QUALITY_RESULT="success",
        INDEPENDENT_ENABLED="true",
        SCOPE_RESULT="skipped",
        SCOPE_REQUESTED="false",
        MUTATION_RESULT="success",
        MUTATION_REQUIRED="false",
        GITHUB_OUTPUT=str(output),
    )
    env.update(change)
    result = subprocess.run(
        ["bash", "-c", jobs["trusted-gate"]["steps"][0]["run"]], env=env
    )
    assert (result.returncode == 0) == (not change)
    assert ("status=pass" in output.read_text()) == (not change)
    if change in ({"SCAN_ERRORS": ""}, {"SECURITY_ISSUES": "bad"}):
        assert "errors=1" in output.read_text().splitlines()


def test_bandit_runs_outside_project_config_and_detects_scan_errors(tmp_path):
    action = ROOT / ".github/actions/isolated-python-scans/action.yml"
    steps = yaml.safe_load(action.read_text())["runs"]["steps"]
    bandit = next(s for s in steps if s.get("id") == "bandit")
    workspace = tmp_path / "workspace"
    source = workspace / "nested/src"
    source.mkdir(parents=True)
    (source / "sample.py").write_text("value = 1")
    temp = tmp_path / "temp"
    temp.mkdir()
    tool = tmp_path / "uvx"
    tool.write_text(
        """#!/usr/bin/env bash
set -eu
[[ "$PWD" == "$RUNNER_TEMP" && "$UV_NO_CONFIG" == 1 ]]
[[ "$1" == --no-config && "$6" == "$GITHUB_WORKSPACE/nested/src" ]]
while [[ "$1" != -o ]]; do shift; done
printf '%s' "$REPORT" > "$2"
"""
    )
    tool.chmod(0o700)
    env = dict(
        os.environ,
        PATH=f"{tmp_path}:{os.environ['PATH']}",
        PROJECT="nested",
        SOURCE="src",
        RUNNER_TEMP=str(temp.resolve()),
        GITHUB_WORKSPACE=str(workspace.resolve()),
        GITHUB_OUTPUT=str(tmp_path / "output"),
        UV_NO_CONFIG=bandit["env"]["UV_NO_CONFIG"],
    )
    for errors in ([], ["unreadable"]):
        env["REPORT"] = json.dumps(
            {"errors": errors, "results": [], "metrics": {"_totals": {"loc": 1}}}
        )
        result = subprocess.run(["bash", "-c", bandit["run"]], env=env, cwd=workspace)
        assert (result.returncode == 0) == (not errors)
