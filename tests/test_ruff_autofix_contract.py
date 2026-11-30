import py_compile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
ACTION = ROOT / ".github" / "actions" / "ruff-autofix" / "action.yml"
COMMENT = ROOT / ".github" / "actions" / "ruff-autofix" / "comment.py"
DOC = ROOT / "docs" / "ruff-autofix.md"


def action():
    return yaml.safe_load(ACTION.read_text())


def run_script():
    steps = action()["runs"]["steps"]
    return next(step["run"] for step in steps if step.get("id") == "autofix")


def test_action_is_composite_and_opt_in():
    data = action()
    assert data["runs"]["using"] == "composite"
    inputs = data["inputs"]
    assert inputs["mode"]["default"] == "patch"
    assert inputs["token"]["default"] == ""
    assert inputs["comment"]["default"] == "true"
    assert set(data["outputs"]) == {"changed", "patch-path"}
    # No workflow template change: the action only exists for callers who opt in.
    templates = list((ROOT / "templates").rglob("*.yml"))
    assert all("ruff-autofix" not in path.read_text() for path in templates)


def test_action_uses_the_shared_environment_and_the_same_ruff_version():
    steps = action()["runs"]["steps"]
    setup = next(step for step in steps if step["name"] == "Setup Python environment")
    assert setup["uses"] == "$/.github/actions/setup-python-env"
    assert setup["with"]["working-directory"] == "${{ inputs.working-directory }}"
    script = run_script()
    assert "uv run ruff --version" in script
    assert "uvx --from ruff==0.16.8 ruff" in script
    assert "check . --fix" in script
    assert "format ." in script


def test_patch_mode_comments_then_fails_without_writing():
    script = run_script()
    after_commit = script.split('if [ "$MODE" = "commit" ]; then', 1)[1].split(
        'if [ "$COMMENT" = "true" ]', 1
    )[1]
    assert "comment.py" in after_commit
    assert "git checkout -- ." in after_commit
    assert "git push" not in after_commit
    assert script.rstrip().endswith("exit 1")
    assert "[ruff-autofix]" in script  # loop marker, never a CI skip tag
    assert "[skip ci]" not in script.lower()


def test_commit_mode_requires_a_token_that_triggers_ci():
    script = run_script()
    commit_mode = script.split('if [ "$MODE" = "commit" ]; then', 1)[1]
    assert 'if [ -z "$TOKEN" ] || [ "$TOKEN" = "$DEFAULT_TOKEN" ]' in commit_mode
    assert "does not trigger CI" in commit_mode
    assert 'if [ -z "$HEAD_REPO" ] || [ "$HEAD_REPO" != "$BASE_REPO" ]' in commit_mode
    assert "git add -u" in commit_mode
    assert (
        'git push "https://x-access-token:${TOKEN}@github.com/${BASE_REPO}.git"'
        in commit_mode
    )
    assert '"HEAD:${HEAD_REF}"' in commit_mode


def test_action_is_generic_and_does_not_name_a_consumer():
    text = ACTION.read_text()
    for consumer in (
        "ai-gateway",
        "ioniq",
        "keryx",
        "solar-monitoring",
        "moto-tracker",
    ):
        assert consumer not in text


def test_comment_helper_only_touches_its_own_marker():
    py_compile.compile(COMMENT, doraise=True)
    text = COMMENT.read_text()
    assert 'MARKER = "<!-- ruff-autofix -->"' in text
    assert "/issues/{number}/comments" in text
    assert "/issues/comments/{comment_id}" in text
    assert "issues/" in text and "pulls/" not in text
    assert DOC.is_file()
