"""Docker build contracts.

OCI image vulnerability scanning is deliberately outside the build critical path.
The registry-side scanner may be enabled independently; workflow-ci must not pretend
that an OCI vulnerability gate exists when it is disabled operationally.
"""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github/actions/docker-build-push/action.yml"
TEXT = ACTION.read_text(encoding="utf-8")
STEPS = {
    block.splitlines()[0].removeprefix("    - name: "): block
    for block in re.split(r"(?=^    - name: )", TEXT, flags=re.MULTILINE)[1:]
}


def test_native_remote_buildkit_retries_once_and_then_fails_closed():
    primary = STEPS["Build and push Docker image"]
    retry = STEPS["Retry native remote BuildKit once"]
    enforce = STEPS["Enforce native Docker build result"]

    assert (
        "continue-on-error: ${{ steps.execution-mode.outputs.use-native == 'true' && steps.native-setup.outcome == 'success' }}"
        in primary
    )
    assert "steps.build.outcome == 'failure'" in retry
    assert "builder: ${{ inputs.push == 'true' && 'native' || steps.local-retry-setup.outputs.name }}" in retry
    assert "steps.build-retry.outcome != 'success'" in enforce
    assert "failure()" in enforce
    assert "failed twice" in enforce
    assert "steps.build.outputs.digest || steps.build-retry.outputs.digest" in TEXT


def test_docker_actions_use_node24_capable_majors():
    assert "docker/login-action@v4" in TEXT
    assert "docker/setup-qemu-action@v4" in TEXT
    assert "docker/setup-buildx-action@v4" in TEXT
    assert "docker/build-push-action@v7" in TEXT
    assert "docker/login-action@v3" not in TEXT
    assert "docker/setup-qemu-action@v3" not in TEXT
    assert "docker/setup-buildx-action@v3" not in TEXT
    assert "docker/build-push-action@v6" not in TEXT


def test_reusable_ci_propagates_native_auto_default():
    reusable = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert (
        'native-multiarch:\n        required: false\n        type: string\n        default: "auto"'
        in reusable
    )
    assert "native-multiarch: ${{ inputs.native-multiarch }}" in reusable


def test_arc_auto_prefers_native_buildkit_and_skips_qemu():
    resolve = STEPS["Resolve Docker build execution mode"]
    qemu = STEPS["Set up QEMU"]
    local = STEPS["Set up Docker Buildx"]
    remote = STEPS["Set up native multi-arch Buildx (remote BuildKit)"]

    assert "NATIVE_MULTIARCH: ${{ inputs.native-multiarch }}" in resolve
    assert "RUNNER_NAME: ${{ runner.name }}" in resolve
    assert '[ "$PUSH_IMAGE" = "true" ]' in resolve
    assert '[[ "$RUNNER_NAME" == arc-runner-* ]]' in resolve
    assert 'echo "use-native=$use_native"' in resolve
    assert "steps.execution-mode.outputs.use-native != 'true'" in qemu
    assert "steps.execution-mode.outputs.use-native != 'true'" in local
    assert "steps.execution-mode.outputs.use-native == 'true'" in remote
    assert 'default: "auto"' in TEXT


def test_explicit_false_keeps_portable_qemu_fallback():
    resolve = STEPS["Resolve Docker build execution mode"]
    qemu = STEPS["Set up QEMU"]

    assert 'case "$NATIVE_MULTIARCH" in' in resolve
    assert "auto|true|false" in resolve
    assert 'handler="qemu-aarch64"' in resolve
    assert 'handler="qemu-x86_64"' in resolve
    assert 'handler="qemu-arm"' in resolve
    assert 'handler_path="/proc/sys/fs/binfmt_misc/$handler"' in resolve
    assert "steps.execution-mode.outputs.needs-qemu == 'true'" in qemu
    assert "steps.execution-mode.outputs.qemu-preinstalled != 'true'" in qemu


def test_unknown_foreign_platform_keeps_qemu_fallback():
    resolve = STEPS["Resolve Docker build execution mode"]
    assert '*) handler="" ;;' in resolve
    assert '[ -z "$handler" ]' in resolve


def test_remote_buildkit_only_adds_requested_architectures():
    remote = STEPS["Set up native multi-arch Buildx (remote BuildKit)"]
    assert 'case "$target" in' in remote
    assert "linux/amd64)" in remote
    assert "linux/arm64)" in remote
    assert "BUILDKIT_AMD64_ENDPOINT" in remote
    assert "BUILDKIT_ARM64_ENDPOINT" in remote
    assert "Unsupported remote BuildKit platform" in remote


def test_filesystem_scan_java_db_and_artifact_contract():
    filesystem = (
        ROOT / ".github" / "actions" / "trivy-filesystem-scan" / "action.yml"
    ).read_text(encoding="utf-8")
    assert (
        'default: "false"'
        in filesystem.split("  upload-scan-artifacts:\n", 1)[1].split("\noutputs:", 1)[
            0
        ]
    )
    assert 'ln -s "$SHARED_DB/java-db" "$LOCAL_CACHE/java-db"' in filesystem
    assert '"$SHARED_DB/java-db/trivy-java.db"' in filesystem
    assert '"$SHARED_DB/java-db/metadata.json"' in filesystem
    assert "TRIVY_SKIP_JAVA_DB_UPDATE:" in filesystem
    assert "inputs.upload-scan-artifacts == 'true' && always()" in filesystem


def test_cosign_prefers_runner_binary_and_fallback_is_same_version():
    detect = STEPS["Detect preinstalled Cosign"]
    install = STEPS["Install Cosign when absent"]
    assert "v3.0.6" in detect
    assert "steps.cosign-runtime.outputs.preinstalled != 'true'" in install
    assert 'cosign-release: "v3.0.6"' in install


def test_build_action_has_no_oci_scan_surface():
    forbidden = (
        "Trivy",
        "trivy",
        "inputs.scan",
        "scan-severity",
        "scan-results",
        "vulnerabilities-found",
        "sarif-file",
        "docker-scan-",
    )
    for token in forbidden:
        assert token not in TEXT


ACTION_STEPS = {
    step["id"]: step
    for step in yaml.safe_load(TEXT)["runs"]["steps"]
    if "id" in step
}


@pytest.mark.parametrize(
    "arch,platforms,mode,runner,push,expected",
    [
        ("x86_64", "linux/amd64", "auto", "arc-runner-test", "false", True),
        ("x86_64", "", "auto", "arc-runner-test", "false", True),
        ("aarch64", "linux/arm64", "auto", "arc-runner-test", "false", True),
        ("aarch64", "", "auto", "arc-runner-test", "false", True),
        ("x86_64", "linux/arm64", "auto", "arc-runner-test", "false", False),
        ("x86_64", "linux/amd64,linux/arm64", "auto", "arc-runner-test", "false", False),
        ("x86_64", "linux/amd64", "false", "arc-runner-test", "false", False),
        ("x86_64", "linux/amd64", "auto", "other-runner", "false", False),
        ("x86_64", "linux/amd64", "true", "other-runner", "false", True),
        ("x86_64", "linux/amd64,linux/arm64", "false", "arc-runner-test", "true", False),
        ("x86_64", "linux/amd64,linux/arm64", "auto", "arc-runner-test", "true", True),
    ],
)
def test_execution_mode_selects_only_runner_native_validation(
    tmp_path, arch, platforms, mode, runner, push, expected
):
    uname = tmp_path / "uname"
    uname.write_text(f"#!/bin/sh\necho {arch}\n")
    uname.chmod(0o755)
    output = tmp_path / "output"
    subprocess.run(
        ["bash", "-e", "-c", ACTION_STEPS["execution-mode"]["run"]],
        env=os.environ
        | {
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "GITHUB_OUTPUT": str(output),
            "REQUESTED_PLATFORMS": platforms,
            "PUSH_IMAGE": push,
            "NATIVE_MULTIARCH": mode,
            "RUNNER_NAME": runner,
        },
        check=True,
        capture_output=True,
        text=True,
    )
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    assert values["use-native"] == str(expected).lower()
    if push == "false":
        assert values["needs-qemu"] == "false"
        assert values["native-platform"] == (
            "linux/amd64" if arch == "x86_64" else "linux/arm64"
        )


def _condition(expression, values):
    """Evaluate the simple AND/OR guards used by the build and fallback steps."""
    expression = expression.removeprefix("${{ ").removesuffix(" }}")

    def atom(term):
        key, op, expected = term.split()
        assert op in ("==", "!=")
        equal = values[key] == expected.strip("'")
        return equal if op == "==" else not equal

    return any(
        all(atom(term) for term in clause.split(" && "))
        for clause in expression.split(" || ")
    )


@pytest.mark.parametrize("arch", ["amd64", "arm64"])
@pytest.mark.parametrize("fail_at", ["", "create", "inspect"])
def test_no_push_remote_bootstrap_and_local_fallback(tmp_path, arch, fail_at):
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\necho "$*" >> "$CALLS"\n'
        '[ "$2" != "$FAIL_AT" ]\n'
    )
    docker.chmod(0o755)
    calls = tmp_path / "calls"
    remote = ACTION_STEPS["native-setup"]
    result = subprocess.run(
        ["bash", "-e", "-c", remote["run"]],
        env=os.environ
        | {
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "CALLS": str(calls),
            "FAIL_AT": fail_at,
            "PUSH_IMAGE": "false",
            "NATIVE_PLATFORM": f"linux/{arch}",
            "REQUESTED_PLATFORMS": "",
            "BUILDKIT_AMD64_ENDPOINT": "tcp://amd64:1234",
            "BUILDKIT_ARM64_ENDPOINT": "tcp://arm64:1234",
        },
        check=False,
        capture_output=True,
        text=True,
    )
    commands = calls.read_text().splitlines()
    assert commands[0] == (
        f"buildx create --name native --driver remote --platform linux/{arch} "
        f"tcp://{arch}:1234"
    )
    assert commands[1:] == (
        [] if fail_at == "create" else ["buildx inspect --bootstrap native"]
    )
    assert (result.returncode != 0) == bool(fail_at)
    assert ("falling back to local Docker Buildx" in result.stdout) == bool(fail_at)

    values = {
        "inputs.push": "false",
        "steps.execution-mode.outputs.use-native": "true",
        "steps.native-setup.outcome": "failure" if fail_at else "success",
        "steps.build.outcome": "failure",
    }
    primary = ACTION_STEPS["build"]
    assert _condition(remote["continue-on-error"], values)
    assert _condition(ACTION_STEPS["local-setup"]["if"], values) == bool(fail_at)
    assert _condition(primary["continue-on-error"], values) != bool(fail_at)
    # A primary local failure is fatal, not retried as a remote failure.
    assert _condition(ACTION_STEPS["local-retry-setup"]["if"], values) != bool(fail_at)
    assert _condition(ACTION_STEPS["build-retry"]["if"], values) != bool(fail_at)

    if not fail_at:
        values["steps.build.outcome"] = "success"
        assert not _condition(ACTION_STEPS["local-retry-setup"]["if"], values)
        assert not _condition(ACTION_STEPS["build-retry"]["if"], values)

    # Release setup remains fatal; release retry never creates a local builder.
    values.update(
        {
            "inputs.push": "true",
            "steps.native-setup.outcome": "success",
            "steps.build.outcome": "failure",
        }
    )
    assert not _condition(remote["continue-on-error"], values)
    assert not _condition(ACTION_STEPS["local-retry-setup"]["if"], values)
    assert _condition(ACTION_STEPS["build-retry"]["if"], values)


def test_validation_retry_loads_locally_without_weakening_build_result():
    primary = ACTION_STEPS["build"]["with"]
    retry = ACTION_STEPS["build-retry"]
    assert "steps.native-setup.outcome == 'success' && 'native'" in primary["builder"]
    assert "steps.local-setup.outputs.name" in primary["builder"]
    assert "steps.execution-mode.outputs.native-platform" in primary["platforms"]
    assert retry["with"]["builder"] == (
        "${{ inputs.push == 'true' && 'native' || steps.local-retry-setup.outputs.name }}"
    )
    assert "continue-on-error" not in retry
    for step in (primary, retry["with"]):
        assert step["load"] == "${{ inputs.push != 'true' }}"
        assert step["push"] == "${{ inputs.push }}"
        assert step["cache-from"] == "${{ steps.cache-plan.outputs.cache-from }}"
        assert step["outputs"].startswith("${{ inputs.push == 'true' &&")
    assert ACTION_STEPS["cache-plan"]["env"]["CACHE_PLATFORMS"] == (
        "${{ inputs.push != 'true' && steps.execution-mode.outputs.native-platform || inputs.platforms }}"
    )
    assert ACTION_STEPS["cache-export"]["if"] == "inputs.push == 'true'"
