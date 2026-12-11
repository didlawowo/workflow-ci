#!/usr/bin/env bash
# Computes the ruff autofix patch of a pull request, comments it, or commits it.
# Called by action.yml; every value comes from environment variables.
set -euo pipefail

MODE=${MODE:-patch}
TOKEN=${TOKEN:-}
DEFAULT_TOKEN=${DEFAULT_TOKEN:-}
COMMENT=${COMMENT:-true}
PR_NUMBER=${PR_NUMBER:-}
PR_HEAD_SHA=${PR_HEAD_SHA:-}
HEAD_REPO=${HEAD_REPO:-}
BASE_REPO=${BASE_REPO:-}
HEAD_REF=${HEAD_REF:-}
ACTION_PATH=${ACTION_PATH:-$(cd "$(dirname "$0")" && pwd)}
PUSH_URL=${PUSH_URL:-}
WORKING_DIRECTORY=${WORKING_DIRECTORY:-.}
MUTATED=0

restore() {
  if [ "$MUTATED" = 1 ]; then
    git checkout -- . 2>/dev/null || true
    # The tree was verified clean before the run: remove what ruff created
    # (caches, temporary files) without touching anything pre-existing.
    git clean -fdq 2>/dev/null || true
  fi
}

fail() {
  restore
  echo "::error title=Ruff autofix::$1" >&2
  exit 2
}

cd "$WORKING_DIRECTORY"

case "$MODE" in
  patch|commit) ;;
  *) fail "mode must be patch or commit" ;;
esac
git rev-parse --is-inside-work-tree >/dev/null 2>&1 \
  || fail "check out the pull request head before this action"
if [ -z "$BASE_REPO" ]; then
  BASE_REPO=${GITHUB_REPOSITORY:-}
fi
if [ -z "$BASE_REPO" ]; then
  fail "repository is unknown"
fi

# Resolve the tool before requiring a clean tree: a dependency sync must not be
# mistaken for a ruff change, and an unavailable ruff must not look like "no fix".
if uv run --no-sync ruff --version >/dev/null 2>&1; then
  RUFF=(uv run --no-sync ruff)
elif uvx --from ruff==0.16.8 ruff --version >/dev/null 2>&1; then
  RUFF=(uvx --from ruff==0.16.8 ruff)
else
  fail "ruff is not runnable (uv or its network access is unavailable)"
fi

if [ -n "$(git status --porcelain)" ]; then
  fail "working tree is not clean; refusing to compute a patch"
fi

# A `pull_request` checkout is the merge commit unless the caller asks for the
# head. Refuse anything else: a patch computed on the merge commit is not the
# pull request's patch, and a commit from it would pollute the branch.
if [ -n "$PR_HEAD_SHA" ] && [ "$(git rev-parse HEAD)" != "$PR_HEAD_SHA" ]; then
  fail "HEAD is not the pull request head; check out ref: \${{ github.event.pull_request.head.sha }}"
fi
if [ "$MODE" = "commit" ] && [ -z "$PR_NUMBER" ]; then
  fail "commit mode only runs on pull_request events"
fi
status=0
MUTATED=1
"${RUFF[@]}" check . --fix --no-cache >/dev/null 2>&1 || status=$?
if [ "$status" -gt 1 ]; then
  fail "ruff check failed to run (exit $status), not a mechanical fix"
fi
status=0
"${RUFF[@]}" format --no-cache . >/dev/null 2>&1 || status=$?
if [ "$status" -ne 0 ]; then
  fail "ruff format failed to run (exit $status)"
fi

# `git diff` ignores untracked files; `git status` does not. Anything outside
# Python sources means the tool or its environment wrote to the repository.
unexpected=$(git status --porcelain | sed 's/^...//' | grep -Ev '\.(py|pyi|ipynb)$' || true)
if [ -n "$unexpected" ]; then
  fail "unexpected files in the patch: $(echo "$unexpected" | tr '\n' ' ')"
fi

PATCH="${RUNNER_TEMP:-/tmp}/ruff-autofix-${GITHUB_RUN_ID:-local}-${GITHUB_JOB:-job}.patch"
git diff > "$PATCH"
if [ ! -s "$PATCH" ]; then
  restore
  echo "changed=false" >> "${GITHUB_OUTPUT:-/dev/null}"
  echo "Ruff reports no mechanical fix."
  exit 0
fi

# A patch after an autofix commit means ruff still disagrees (version or config
# changed). Refuse instead of pushing in a loop, and never report success.
if [ "$MODE" = "commit" ] && git log -1 --format=%B | grep -qF '[ruff-autofix]'; then
  fail "last commit is an autofix and a patch remains; refusing to loop"
fi

# Only Python sources belong to a ruff patch. Anything else means the tool or
# its environment modified the repository.
# A fence longer than any tilde run in the patch cannot be closed early.
FENCE_WIDTH=$(awk '{ line=$0; while (match(line, /~+/)) { if (RLENGTH>m) m=RLENGTH; line=substr(line,RSTART+RLENGTH) } } END { n=m+3; if (n<3) n=3; print n }' "$PATCH")
FENCE=$(printf '%*s' "$FENCE_WIDTH" '' | tr ' ' '~')

echo "changed=true" >> "${GITHUB_OUTPUT:-/dev/null}"
echo "patch-path=$PATCH" >> "${GITHUB_OUTPUT:-/dev/null}"
{
  echo "## Ruff autofix"
  echo
  echo "Combined \`ruff check --fix\` and \`ruff format\` patch. Apply it with \`git apply\` (paths are repository-relative)."
  echo
  echo "${FENCE}diff"
  cat "$PATCH"
  echo "$FENCE"
} >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
echo "::error title=Ruff autofix::mechanical fixes available in: $(git diff --name-only | tr '\n' ' ')"

if [ "$MODE" = "patch" ]; then
  if [ "$COMMENT" = "true" ] && [ -n "$PR_NUMBER" ] && [ -n "$HEAD_REPO" ] && [ "$HEAD_REPO" = "$BASE_REPO" ]; then
    GITHUB_TOKEN="$DEFAULT_TOKEN" python3 "$ACTION_PATH/comment.py" "$PR_NUMBER" "$PATCH" \
      || echo "::warning title=Ruff autofix::could not post the patch comment"
  fi
  restore
  exit 1
fi

if [ -z "$TOKEN" ] || [ "$TOKEN" = "$DEFAULT_TOKEN" ]; then
  fail "commit mode needs a bot/app token; github.token is refused because its push does not trigger CI"
fi
if [ -z "$HEAD_REPO" ] || [ "$HEAD_REPO" != "$BASE_REPO" ] || [ -z "$HEAD_REF" ]; then
  fail "commit mode refuses fork pull requests"
fi

export TOKEN
REMOTE_URL=${PUSH_URL:-https://github.com/${BASE_REPO}.git}
REMOTE_HEAD=$(git -c 'credential.helper=!f() { echo username=x-access-token; echo "password=$TOKEN"; }; f' \
  ls-remote "$REMOTE_URL" "refs/heads/${HEAD_REF}" | awk '{print $1}')
if [ -z "$REMOTE_HEAD" ]; then
  fail "branch ${HEAD_REF} not found on the remote"
fi
if [ -n "$PR_HEAD_SHA" ] && [ "$REMOTE_HEAD" != "$PR_HEAD_SHA" ]; then
  fail "remote branch ${HEAD_REF} is not at the pull request head"
fi

git config user.name 'github-actions[bot]'
git config user.email '41898282+github-actions[bot]@users.noreply.github.com'
git add -u
git commit -m "chore(ruff): autofix [ruff-autofix]"

# The token stays out of the URL and the command line: the credential helper
# reads it from the environment, which git never prints.
if ! git -c 'credential.helper=!f() { echo username=x-access-token; echo "password=$TOKEN"; }; f' \
  push "$REMOTE_URL" "HEAD:${HEAD_REF}"; then
  fail "push failed; the local autofix commit was not published"
fi
echo "::notice title=Ruff autofix::autofix pushed to ${HEAD_REF}; the token push triggers CI again"
