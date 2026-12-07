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


def _run_execution_mode(
    tmp_path,
    *,
    arch="x86_64",
    platforms="",
    mode="auto",
    runner="arc-runner-test",
    push="false",
    event="push",
    ref="refs/heads/main",
    default_branch="main",
    repo_private="true",
    head_fork="false",
    amd64_endpoint="tcp://amd64-release:1234",
    arm64_endpoint="tcp://arm64-release:1234",
    untrusted_endpoint="tcp://untrusted-amd64:1234",
):
    """Exécute réellement l'étape execution-mode avec un uname simulé."""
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
            "EVENT_NAME": event,
            "GIT_REF": ref,
            "DEFAULT_BRANCH": default_branch,
            "REPO_PRIVATE": repo_private,
            "HEAD_FORK": head_fork,
            "BUILDKIT_AMD64_ENDPOINT": amd64_endpoint,
            "BUILDKIT_ARM64_ENDPOINT": arm64_endpoint,
            "BUILDKIT_UNTRUSTED_AMD64_ENDPOINT": untrusted_endpoint,
        },
        check=True,
        capture_output=True,
        text=True,
    )
    return dict(line.split("=", 1) for line in output.read_text().splitlines())


@pytest.mark.parametrize(
    "event,ref,default_branch,expected_trust",
    [
        ("push", "refs/heads/main", "main", "trusted"),
        ("release", "refs/tags/v1.0.0", "main", "trusted"),
        ("schedule", "refs/heads/main", "main", "trusted"),
        # Le contexte d'un `schedule` ne porte pas `repository` : branche par défaut vide.
        ("schedule", "refs/heads/main", "", "trusted"),
        ("push", "refs/tags/v1.0.0", "", "trusted"),
        ("merge_group", "refs/heads/gh-readonly-queue/main/pr-1", "main", "untrusted"),
        ("repository_dispatch", "refs/heads/main", "main", "untrusted"),
        ("workflow_dispatch", "refs/heads/main", "main", "trusted"),
        ("workflow_dispatch", "refs/heads/feature", "main", "untrusted"),
        ("pull_request", "refs/heads/main", "main", "untrusted"),
        ("pull_request_target", "refs/heads/main", "main", "untrusted"),
        ("push", "refs/heads/feature", "main", "untrusted"),
        ("push", "refs/heads/main", "", "untrusted"),
    ],
)
def test_execution_mode_trust_follows_event_and_ref(
    tmp_path, event, ref, default_branch, expected_trust
):
    values = _run_execution_mode(
        tmp_path,
        event=event,
        ref=ref,
        default_branch=default_branch,
        push="true",
        mode="true",
        runner="other-runner",
    )
    assert values["trust"] == expected_trust


def test_execution_mode_refuses_invalid_native_multiarch(tmp_path):
    result = subprocess.run(
        ["bash", "-e", "-c", ACTION_STEPS["execution-mode"]["run"]],
        env=os.environ
        | {
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "GITHUB_OUTPUT": str(tmp_path / "output"),
            "REQUESTED_PLATFORMS": "linux/amd64",
            "PUSH_IMAGE": "false",
            "NATIVE_MULTIARCH": "maybe",
            "RUNNER_NAME": "arc-runner-test",
            "EVENT_NAME": "push",
            "GIT_REF": "refs/heads/main",
            "DEFAULT_BRANCH": "main",
            "REPO_PRIVATE": "true",
            "HEAD_FORK": "false",
            "BUILDKIT_AMD64_ENDPOINT": "tcp://amd64-release:1234",
            "BUILDKIT_ARM64_ENDPOINT": "tcp://arm64-release:1234",
            "BUILDKIT_UNTRUSTED_AMD64_ENDPOINT": "tcp://untrusted-amd64:1234",
        },
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode != 0
    assert "Invalid native-multiarch" in result.stdout


@pytest.mark.parametrize(
    "arch,platforms,mode,runner,repo_private,head_fork,push,expected_use_native",
    [
        ("x86_64", "", "auto", "arc-runner-test", "true", "false", "false", True),
        ("x86_64", "linux/amd64", "auto", "arc-runner-test", "true", "false", "true", True),
        ("x86_64", "linux/amd64", "true", "other-runner", "true", "false", "false", True),
        ("x86_64", "linux/amd64", "auto", "arc-runner-test", "true", "true", "false", False),
        ("x86_64", "linux/amd64", "auto", "arc-runner-test", "false", "false", "false", False),
        ("x86_64", "linux/amd64,linux/arm64", "auto", "arc-runner-test", "true", "false", "false", False),
        ("aarch64", "linux/arm64", "auto", "arc-runner-test", "true", "false", "false", False),
        ("x86_64", "linux/arm64", "auto", "arc-runner-test", "true", "false", "false", False),
        ("x86_64", "linux/amd64", "false", "arc-runner-test", "true", "false", "false", False),
        ("x86_64", "linux/amd64", "auto", "other-runner", "true", "false", "false", False),
    ],
)
def test_untrusted_buildkit_selection_uses_only_untrusted_worker(
    tmp_path,
    arch,
    platforms,
    mode,
    runner,
    repo_private,
    head_fork,
    push,
    expected_use_native,
):
    amd64_endpoint = "tcp://amd64-release:1234"
    arm64_endpoint = "tcp://arm64-release:1234"
    untrusted_endpoint = "tcp://untrusted-amd64:1234"

    values = _run_execution_mode(
        tmp_path,
        arch=arch,
        platforms=platforms,
        mode=mode,
        runner=runner,
        push=push,
        event="pull_request",
        ref="refs/heads/pr",
        default_branch="main",
        repo_private=repo_private,
        head_fork=head_fork,
        amd64_endpoint=amd64_endpoint,
        arm64_endpoint=arm64_endpoint,
        untrusted_endpoint=untrusted_endpoint,
    )

    assert values["trust"] == "untrusted"
    assert values["use-native"] == str(expected_use_native).lower()

    if expected_use_native:
        assert values["single-node"] == "true"
        assert values["remote-endpoint"] == untrusted_endpoint
    else:
        assert values["single-node"] == "false"
        assert values["remote-endpoint"] == ""

    assert values["remote-endpoint"] not in (amd64_endpoint, arm64_endpoint)


@pytest.mark.parametrize(
    "arch,platforms,mode,runner,expected_endpoint",
    [
        ("x86_64", "linux/amd64", "auto", "arc-runner-test", "amd64"),
        ("x86_64", "", "auto", "arc-runner-test", "amd64"),
        ("aarch64", "linux/arm64", "auto", "arc-runner-test", "arm64"),
        ("aarch64", "", "auto", "arc-runner-test", "arm64"),
        ("x86_64", "linux/amd64", "true", "other-runner", "amd64"),
    ],
)
def test_trusted_no_push_uses_runner_native_release_endpoint(
    tmp_path, arch, platforms, mode, runner, expected_endpoint
):
    amd64_endpoint = "tcp://amd64-release:1234"
    arm64_endpoint = "tcp://arm64-release:1234"
    untrusted_endpoint = "tcp://untrusted-amd64:1234"

    values = _run_execution_mode(
        tmp_path,
        arch=arch,
        platforms=platforms,
        mode=mode,
        runner=runner,
        push="false",
        event="push",
        ref="refs/heads/main",
        default_branch="main",
        amd64_endpoint=amd64_endpoint,
        arm64_endpoint=arm64_endpoint,
        untrusted_endpoint=untrusted_endpoint,
    )

    assert values["trust"] == "trusted"
    assert values["use-native"] == "true"
    assert values["single-node"] == "true"
    assert values["remote-endpoint"] == {
        "amd64": amd64_endpoint,
        "arm64": arm64_endpoint,
    }[expected_endpoint]


@pytest.mark.parametrize(
    "arch,platforms,mode,runner",
    [
        ("x86_64", "linux/arm64", "auto", "arc-runner-test"),
        ("x86_64", "linux/amd64,linux/arm64", "auto", "arc-runner-test"),
        ("aarch64", "linux/amd64", "auto", "arc-runner-test"),
        ("x86_64", "linux/amd64", "false", "arc-runner-test"),
        ("x86_64", "linux/amd64", "auto", "other-runner"),
    ],
)
def test_trusted_no_push_keeps_local_path_when_not_runner_native(
    tmp_path, arch, platforms, mode, runner
):
    values = _run_execution_mode(
        tmp_path,
        arch=arch,
        platforms=platforms,
        mode=mode,
        runner=runner,
        push="false",
        event="push",
        ref="refs/heads/main",
        default_branch="main",
    )

    assert values["trust"] == "trusted"
    assert values["use-native"] == "false"
    assert values["single-node"] == "false"
    assert values["remote-endpoint"] == ""


@pytest.mark.parametrize("mode", ["auto", "true"])
def test_trusted_push_multiplatform_uses_native_without_single_node(tmp_path, mode):
    values = _run_execution_mode(
        tmp_path,
        arch="x86_64",
        platforms="linux/amd64,linux/arm64",
        mode=mode,
        runner="arc-runner-test",
        push="true",
        event="push",
        ref="refs/heads/main",
        default_branch="main",
    )

    assert values["trust"] == "trusted"
    assert values["use-native"] == "true"
    assert values["single-node"] == "false"
    assert values["remote-endpoint"] == ""


def test_trusted_push_with_false_native_multiarch_keeps_local_path(tmp_path):
    values = _run_execution_mode(
        tmp_path,
        arch="x86_64",
        platforms="linux/amd64,linux/arm64",
        mode="false",
        runner="arc-runner-test",
        push="true",
        event="push",
        ref="refs/heads/main",
        default_branch="main",
    )

    assert values["trust"] == "trusted"
    assert values["use-native"] == "false"
    assert values["single-node"] == "false"
    assert values["remote-endpoint"] == ""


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
def test_single_node_native_setup_bootstraps_remote_endpoint_and_falls_back(
    tmp_path, arch, fail_at
):
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/sh\necho "$*" >> "$CALLS"\n'
        '[ "$2" != "$FAIL_AT" ]\n'
    )
    docker.chmod(0o755)

    timeout = tmp_path / "timeout"
    timeout.write_text('#!/bin/sh\nshift\nexec "$@"\n')
    timeout.chmod(0o755)

    calls = tmp_path / "calls"
    remote = ACTION_STEPS["native-setup"]
    endpoint = f"tcp://{arch}-endpoint:1234"

    result = subprocess.run(
        ["bash", "-e", "-c", remote["run"]],
        env=os.environ
        | {
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "CALLS": str(calls),
            "FAIL_AT": fail_at,
            "SINGLE_NODE": "true",
            "REMOTE_ENDPOINT": endpoint,
            "NATIVE_PLATFORM": f"linux/{arch}",
            "REQUESTED_PLATFORMS": f"linux/{arch}",
            "BUILDKIT_AMD64_ENDPOINT": "tcp://amd64-release:1234",
            "BUILDKIT_ARM64_ENDPOINT": "tcp://arm64-release:1234",
        },
        check=False,
        capture_output=True,
        text=True,
    )

    commands = calls.read_text().splitlines()
    assert commands[0] == (
        f"buildx create --name native --driver remote --platform linux/{arch} {endpoint}"
    )
    assert commands[1:] == (
        [] if fail_at == "create" else ["buildx inspect --bootstrap native"]
    )
    assert (result.returncode != 0) == bool(fail_at)
    assert ("falling back to local Docker Buildx" in result.stdout) == bool(fail_at)


def test_native_setup_continue_on_error_only_single_node():
    expression = ACTION_STEPS["native-setup"]["continue-on-error"]
    assert _condition(
        expression,
        {"steps.execution-mode.outputs.single-node": "true"},
    )
    assert not _condition(
        expression,
        {"steps.execution-mode.outputs.single-node": "false"},
    )


def test_single_node_remote_build_failure_retries_with_local_builder():
    values = {
        "steps.execution-mode.outputs.single-node": "true",
        "steps.execution-mode.outputs.use-native": "true",
        "steps.native-setup.outcome": "success",
        "steps.build.outcome": "failure",
    }

    assert _condition(ACTION_STEPS["local-retry-setup"]["if"], values)
    assert _condition(ACTION_STEPS["build-retry"]["if"], values)

    retry_builder = ACTION_STEPS["build-retry"]["with"]["builder"]
    assert "steps.execution-mode.outputs.single-node != 'true' && 'native'" in retry_builder
    assert "|| steps.local-retry-setup.outputs.name" in retry_builder
    assert _condition(
        "steps.execution-mode.outputs.single-node != 'true'",
        values,
    ) is False


def test_multi_node_remote_build_failure_retries_with_native_builder():
    values = {
        "steps.execution-mode.outputs.single-node": "false",
        "steps.execution-mode.outputs.use-native": "true",
        "steps.native-setup.outcome": "success",
        "steps.build.outcome": "failure",
    }

    assert not _condition(ACTION_STEPS["local-retry-setup"]["if"], values)
    assert _condition(ACTION_STEPS["build-retry"]["if"], values)

    retry_builder = ACTION_STEPS["build-retry"]["with"]["builder"]
    assert "steps.execution-mode.outputs.single-node != 'true' && 'native'" in retry_builder
    assert _condition(
        "steps.execution-mode.outputs.single-node != 'true'",
        values,
    ) is True


def test_enforce_native_build_result_does_not_apply_in_single_node():
    enforce = STEPS["Enforce native Docker build result"]
    enforce_if = re.search(r"^\s*if: (.+)$", enforce, re.MULTILINE).group(1)

    assert "failure()" in enforce_if
    assert "steps.execution-mode.outputs.single-node != 'true'" in enforce_if
    assert "steps.execution-mode.outputs.use-native == 'true'" in enforce_if
    assert "steps.build.outcome == 'failure'" in enforce_if
    assert "steps.build-retry.outcome != 'success'" in enforce_if

    guard = re.sub(r"failure\(\)\s*&&\s*", "", enforce_if, count=1)
    guard = re.sub(r"\s*&&\s*failure\(\)", "", guard, count=1)
    guard = guard.replace("failure()", "").strip(" &")

    values = {
        "steps.execution-mode.outputs.single-node": "false",
        "steps.execution-mode.outputs.use-native": "true",
        "steps.build.outcome": "failure",
        "steps.build-retry.outcome": "failure",
    }
    assert _condition(guard, values)

    values["steps.execution-mode.outputs.single-node"] = "true"
    assert not _condition(guard, values)


def test_cache_export_requires_push_and_trusted_build():
    expression = ACTION_STEPS["cache-export"]["if"]

    assert _condition(
        expression,
        {
            "inputs.push": "true",
            "steps.execution-mode.outputs.trust": "trusted",
        },
    )
    assert not _condition(
        expression,
        {
            "inputs.push": "true",
            "steps.execution-mode.outputs.trust": "untrusted",
        },
    )
    assert not _condition(
        expression,
        {
            "inputs.push": "false",
            "steps.execution-mode.outputs.trust": "trusted",
        },
    )


def test_build_outputs_add_insecure_registry_only_after_successful_remote_setup():
    outputs = ACTION_STEPS["build"]["with"]["outputs"]
    assert "inputs.push == 'true'" in outputs
    assert "inputs.registry-plain-http == 'true'" in outputs
    assert "steps.execution-mode.outputs.use-native == 'true'" in outputs
    assert "steps.native-setup.outcome == 'success'" in outputs
    assert "registry.insecure=true" in outputs


def test_build_retry_outputs_never_add_insecure_registry_in_single_node():
    outputs = ACTION_STEPS["build-retry"]["with"]["outputs"]
    assert "inputs.push == 'true'" in outputs
    assert "inputs.registry-plain-http == 'true'" in outputs
    assert "steps.execution-mode.outputs.single-node != 'true'" in outputs
    assert "registry.insecure=true" in outputs


def test_primary_build_uses_native_builder_only_after_successful_remote_setup():
    builder = ACTION_STEPS["build"]["with"]["builder"]
    assert "steps.execution-mode.outputs.use-native == 'true'" in builder
    assert "steps.native-setup.outcome == 'success'" in builder
    assert "'native'" in builder
    assert "steps.local-setup.outputs.name" in builder


def test_primary_build_platforms_use_native_platform_for_local_validation():
    platforms = ACTION_STEPS["build"]["with"]["platforms"]
    assert "inputs.push == 'true' && inputs.platforms" in platforms
    assert "steps.native-setup.outcome == 'success'" in platforms
    assert "steps.execution-mode.outputs.native-platform" in platforms


def test_retry_build_loads_locally_without_weakening_build_result():
    retry = ACTION_STEPS["build-retry"]
    assert retry["with"]["load"] == "${{ inputs.push != 'true' }}"
    assert retry["with"]["push"] == "${{ inputs.push }}"
    assert retry["with"]["cache-from"] == "${{ steps.cache-plan.outputs.cache-from }}"
    assert "continue-on-error" not in retry


def test_digest_output_falls_back_from_primary_to_retry():
    assert "steps.build.outputs.digest || steps.build-retry.outputs.digest" in TEXT
